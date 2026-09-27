"""Streamlit UI for Real-Time Audio Transcription."""

import html
from queue import Queue

import streamlit as st

import audio_sources
from audio_sources import PAREC_AVAILABLE, SOUNDDEVICE_AVAILABLE
from hardware_utils import get_gpu_info
from realtime_transcriber import RealtimeTranscriber, TranscriptionSegment

# Probing hardware on every 0.5 s refresh ran nvidia-smi and re-enumerated
# audio devices twice a second while recording.
get_gpu_info = st.cache_resource(get_gpu_info)

# Page config
st.set_page_config(
    page_title="Live Transcription",
    page_icon="🎤",
    layout="wide"
)

# Custom CSS
st.markdown("""
<style>
    .live-text {
        font-size: 1.2em;
        line-height: 1.8;
        padding: 20px;
        background-color: #1E1E1E;
        border-radius: 10px;
        min-height: 300px;
        max-height: 500px;
        overflow-y: auto;
    }
    .live-segment {
        margin: 5px 0;
        padding: 8px 12px;
        background-color: #2D2D2D;
        border-radius: 5px;
        border-left: 3px solid #4CAF50;
    }
    .live-segment-new {
        background-color: #3D4A3E;
        animation: fadeIn 0.3s ease-in;
    }
    @keyframes fadeIn {
        from { opacity: 0; transform: translateY(-10px); }
        to { opacity: 1; transform: translateY(0); }
    }
    .timestamp {
        color: #888;
        font-size: 0.8em;
        margin-right: 10px;
    }
    .status-recording {
        color: #ff4444;
        animation: pulse 1s infinite;
    }
    @keyframes pulse {
        0%, 100% { opacity: 1; }
        50% { opacity: 0.5; }
    }
</style>
""", unsafe_allow_html=True)


@st.cache_data(ttl=30)
def get_capture_options():
    """(label, kwargs for RealtimeTranscriber.start) for every usable input."""
    options = []
    if PAREC_AVAILABLE:
        for src in audio_sources.list_pulseaudio_sources():
            options.append((f"PulseAudio: {src}", {"use_parec": True, "parec_source": src}))
    if SOUNDDEVICE_AVAILABLE:
        options.append(("Default input device", {"device_index": None}))
        for dev in audio_sources.list_input_devices():
            options.append((dev["name"], {"device_index": dev["index"]}))
    # Put the monitor most likely to carry system audio first.
    monitor = audio_sources.pick_monitor_source() if PAREC_AVAILABLE else None
    options.sort(key=lambda o: o[1].get("parec_source") != monitor)
    return options


def drain_queue():
    q = st.session_state.segment_queue
    while not q.empty():
        st.session_state.transcript_segments.append(q.get())


def transcript_to_text(segments):
    return "\n".join(f"[{s['start']:.1f}s - {s['end']:.1f}s] {s['text']}" for s in segments)


def render_transcript():
    drain_queue()
    segments = st.session_state.transcript_segments

    transcriber = st.session_state.transcriber
    if transcriber is not None and not transcriber.is_running:
        # Capture failed on its own (bad device, parec exited, model load).
        # Stop cleanly so buffered audio is still transcribed, then report.
        st.session_state.last_error = transcriber.error
        transcriber.stop()
        st.session_state.transcriber = None
        st.session_state.is_recording = False
        drain_queue()
        st.rerun()

    st.markdown("### 📝 Live Transcript")
    if segments:
        # Escape the text: it is model output going into raw HTML.
        rows = "".join(
            f'<div class="live-segment{" live-segment-new" if i == len(segments) - 1 else ""}">'
            f'<span class="timestamp">[{seg["start"]:.1f}s]</span>{html.escape(seg["text"])}</div>'
            for i, seg in enumerate(segments)
        )
        st.markdown(f'<div class="live-text">{rows}</div>', unsafe_allow_html=True)
    elif st.session_state.is_recording:
        st.info("🎤 Listening... text appears when the speaker pauses")
    else:
        st.info("🎤 Click **Start** to begin live transcription")

    c1, c2 = st.columns(2)
    c1.metric("Segments", len(segments))
    c2.metric("Words", sum(len(s["text"].split()) for s in segments))

    if segments and not st.session_state.is_recording:
        st.download_button(
            "📥 Download Transcript",
            transcript_to_text(segments),
            file_name="live_transcript.txt",
            mime="text/plain",
            use_container_width=True
        )


def main():
    st.title("🎤 Live Transcription")
    st.markdown("*Real-time audio transcription powered by Whisper*")
    st.markdown("---")

    if not SOUNDDEVICE_AVAILABLE and not PAREC_AVAILABLE:
        st.error("⚠️ No audio capture backend available!")
        st.code("pip install sounddevice", language="bash")
        st.info("On Linux you also need `sudo apt install libportaudio2`, "
                "or `pulseaudio-utils` for system audio via parec.")
        return

    # Initialize session state
    for key, default in (
        ("is_recording", False),
        ("transcriber", None),
        ("transcript_segments", []),
        ("segment_queue", Queue()),
        ("last_error", None),
    ):
        if key not in st.session_state:
            st.session_state[key] = default

    # Sidebar settings
    st.sidebar.markdown("### ⚙️ Settings")
    recording = st.session_state.is_recording

    options = get_capture_options()
    labels = [label for label, _ in options]
    selected_label = st.sidebar.selectbox(
        "Audio Source",
        labels,
        disabled=recording,
        help="PulseAudio monitors capture system audio; devices capture a microphone"
    )
    capture_kwargs = options[labels.index(selected_label)][1]

    model_options = {
        "tiny": "⚡ Tiny (fastest)",
        "base": "🚀 Base (fast)",
        "small": "⚖️ Small (balanced)",
    }
    selected_model = st.sidebar.selectbox(
        "Model",
        list(model_options.keys()),
        format_func=lambda x: model_options[x],
        index=0,
        disabled=recording,
        help="Smaller models = faster response time"
    )

    max_chunk = st.sidebar.slider(
        "Max chunk (seconds)",
        min_value=2.0,
        max_value=15.0,
        value=6.0,
        step=0.5,
        disabled=recording,
        help="Text is emitted when the speaker pauses. During continuous speech "
             "it is emitted after this long at most. Longer = more context, more delay."
    )

    language = st.sidebar.text_input(
        "Language code (blank = auto)", value="", disabled=recording,
        help="Setting this is recommended: detecting language from a few "
             "seconds of audio is unreliable"
    ).strip() or None

    # Device (CPU/GPU)
    gpu = get_gpu_info()
    if gpu["available"]:
        use_gpu = st.sidebar.checkbox("Use GPU", value=True, disabled=recording)
        device = "cuda" if use_gpu else "cpu"
    else:
        st.sidebar.warning("No usable CUDA GPU - using CPU")
        device = "cpu"

    st.sidebar.markdown("---")
    st.sidebar.markdown("### 💡 Tips")
    st.sidebar.markdown("""
    - Use **tiny** model for fastest response
    - For system audio, pick a PulseAudio `.monitor` source
    - Set the language if you know it
    """)

    col1, col2 = st.columns([2, 1])

    with col2:
        st.markdown("### 🎚️ Controls")
        if recording:
            st.markdown('<p class="status-recording">🔴 Recording...</p>', unsafe_allow_html=True)
        else:
            st.markdown("⚪ Ready")

        col_btn1, col_btn2 = st.columns(2)
        with col_btn1:
            start_btn = st.button("▶️ Start", disabled=recording, use_container_width=True)
        with col_btn2:
            stop_btn = st.button("⏹️ Stop", disabled=not recording, use_container_width=True)

        if st.button("🗑️ Clear", disabled=recording, use_container_width=True):
            st.session_state.transcript_segments = []
            st.rerun()

        if st.session_state.last_error:
            st.error(st.session_state.last_error)

    if start_btn:
        # The callback runs on the transcriber's worker thread, where
        # st.session_state is not bound to this session. Close over the queue
        # object itself; reading it through st.session_state there raised
        # AttributeError and every segment was lost.
        segment_queue = st.session_state.segment_queue

        def on_transcription(segment: TranscriptionSegment):
            segment_queue.put({
                'text': segment.text,
                'start': segment.start_time,
                'end': segment.end_time
            })

        transcriber = RealtimeTranscriber(
            model_size=selected_model,
            device=device,
            max_chunk_duration=max_chunk,
            language=language,
            on_transcription=on_transcription
        )
        st.session_state.transcript_segments = []
        st.session_state.last_error = None
        try:
            transcriber.start(**capture_kwargs)
        except RuntimeError as e:
            st.session_state.last_error = str(e)
        else:
            st.session_state.transcriber = transcriber
            st.session_state.is_recording = True
        st.rerun()

    if stop_btn and st.session_state.transcriber:
        with st.spinner("Transcribing the last buffered audio..."):
            st.session_state.transcriber.stop()
        st.session_state.is_recording = False
        st.session_state.transcriber = None
        st.rerun()

    with col1:
        # Only this panel refreshes while recording, not the whole page.
        st.fragment(render_transcript, run_every=0.5 if recording else None)()


if __name__ == "__main__":
    main()
