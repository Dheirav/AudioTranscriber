"""Streamlit UI for Real-Time Audio Transcription."""

import streamlit as st
import time
import threading
from queue import Queue

try:
    import sounddevice as sd
    SOUNDDEVICE_AVAILABLE = True
except ImportError:
    SOUNDDEVICE_AVAILABLE = False

from hardware_utils import get_gpu_info, recommend_settings
from realtime_transcriber import RealtimeTranscriber, TranscriptionSegment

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


def get_audio_devices():
    """Get list of audio input devices."""
    if not SOUNDDEVICE_AVAILABLE:
        return []
    
    devices = []
    for i, dev in enumerate(sd.query_devices()):
        if dev['max_input_channels'] > 0:
            devices.append({
                'index': i,
                'name': dev['name'],
                'channels': dev['max_input_channels']
            })
    return devices


def main():
    st.title("🎤 Live Transcription")
    st.markdown("*Real-time audio transcription powered by Whisper*")
    st.markdown("---")
    
    # Check if sounddevice is available
    if not SOUNDDEVICE_AVAILABLE:
        st.error("⚠️ `sounddevice` library not installed!")
        st.code("pip install sounddevice", language="bash")
        st.info("On Linux, you may also need: `sudo apt install libportaudio2`")
        return
    
    # Initialize session state
    if 'is_recording' not in st.session_state:
        st.session_state.is_recording = False
    if 'transcriber' not in st.session_state:
        st.session_state.transcriber = None
    if 'transcript_segments' not in st.session_state:
        st.session_state.transcript_segments = []
    if 'segment_queue' not in st.session_state:
        st.session_state.segment_queue = Queue()
    
    # Sidebar settings
    st.sidebar.markdown("### ⚙️ Settings")
    
    # Audio device selection
    devices = get_audio_devices()
    device_names = ["Default"] + [d['name'] for d in devices]
    device_indices = [None] + [d['index'] for d in devices]
    
    selected_device_name = st.sidebar.selectbox(
        "Audio Input Device",
        device_names,
        help="Select your microphone or audio loopback device"
    )
    selected_device_idx = device_indices[device_names.index(selected_device_name)]
    
    # Model selection (recommend tiny/base for real-time)
    model_options = {
        "tiny": "⚡ Tiny (Fastest, ~1-2s delay)",
        "base": "🚀 Base (Fast, ~2-3s delay)",
        "small": "⚖️ Small (Balanced, ~3-5s delay)",
    }
    
    selected_model = st.sidebar.selectbox(
        "Model",
        list(model_options.keys()),
        format_func=lambda x: model_options[x],
        index=0,
        help="Smaller models = faster response time"
    )
    
    # Chunk duration
    chunk_duration = st.sidebar.slider(
        "Chunk Duration (seconds)",
        min_value=2.0,
        max_value=5.0,
        value=3.0,
        step=0.5,
        help="Longer chunks = more context but more delay"
    )
    
    # Device (CPU/GPU)
    gpu = get_gpu_info()
    if gpu["available"]:
        use_gpu = st.sidebar.checkbox("Use GPU", value=True)
        device = "cuda" if use_gpu else "cpu"
        compute_type = "float16" if use_gpu else "int8"
    else:
        st.sidebar.warning("No GPU detected - using CPU")
        device = "cpu"
        compute_type = "int8"
    
    st.sidebar.markdown("---")
    st.sidebar.markdown("### 💡 Tips")
    st.sidebar.markdown("""
    - Use **tiny** model for fastest response
    - For system audio, use a loopback device
    - Shorter chunks = less delay but less context
    """)
    
    # Main content
    col1, col2 = st.columns([2, 1])
    
    with col1:
        st.markdown("### 📝 Live Transcript")
        
        # Transcript display area
        transcript_container = st.container()
        
    with col2:
        st.markdown("### 🎚️ Controls")
        
        # Status indicator
        if st.session_state.is_recording:
            st.markdown('<p class="status-recording">🔴 Recording...</p>', unsafe_allow_html=True)
        else:
            st.markdown("⚪ Ready")
        
        # Start/Stop buttons
        col_btn1, col_btn2 = st.columns(2)
        
        with col_btn1:
            start_btn = st.button(
                "▶️ Start",
                disabled=st.session_state.is_recording,
                use_container_width=True
            )
        
        with col_btn2:
            stop_btn = st.button(
                "⏹️ Stop",
                disabled=not st.session_state.is_recording,
                use_container_width=True
            )
        
        # Clear transcript
        if st.button("🗑️ Clear", use_container_width=True):
            st.session_state.transcript_segments = []
            st.rerun()
        
        # Stats
        st.markdown("### 📊 Stats")
        st.metric("Segments", len(st.session_state.transcript_segments))
        
        word_count = sum(len(s['text'].split()) for s in st.session_state.transcript_segments)
        st.metric("Words", word_count)
    
    # Handle start
    if start_btn:
        def on_transcription(segment: TranscriptionSegment):
            st.session_state.segment_queue.put({
                'text': segment.text,
                'start': segment.start_time,
                'end': segment.end_time
            })
        
        st.session_state.transcriber = RealtimeTranscriber(
            model_size=selected_model,
            device=device,
            compute_type=compute_type,
            chunk_duration=chunk_duration,
            on_transcription=on_transcription
        )
        
        st.session_state.transcriber.start(device_index=selected_device_idx)
        st.session_state.is_recording = True
        st.session_state.transcript_segments = []
        st.rerun()
    
    # Handle stop
    if stop_btn and st.session_state.transcriber:
        st.session_state.transcriber.stop()
        st.session_state.is_recording = False
        st.session_state.transcriber = None
        st.rerun()
    
    # Update transcript display
    with transcript_container:
        # Check for new segments
        while not st.session_state.segment_queue.empty():
            segment = st.session_state.segment_queue.get()
            st.session_state.transcript_segments.append(segment)
        
        if st.session_state.transcript_segments:
            # Display segments
            transcript_html = '<div class="live-text">'
            for i, seg in enumerate(st.session_state.transcript_segments):
                is_new = i == len(st.session_state.transcript_segments) - 1
                css_class = "live-segment live-segment-new" if is_new else "live-segment"
                transcript_html += f'''
                <div class="{css_class}">
                    <span class="timestamp">[{seg['start']:.1f}s]</span>
                    {seg['text']}
                </div>
                '''
            transcript_html += '</div>'
            st.markdown(transcript_html, unsafe_allow_html=True)
        else:
            st.info("🎤 Click **Start** to begin live transcription")
        
        # Auto-refresh while recording
        if st.session_state.is_recording:
            time.sleep(0.5)
            st.rerun()
    
    # Download transcript
    if st.session_state.transcript_segments:
        st.markdown("---")
        full_text = "\n".join(
            f"[{s['start']:.1f}s - {s['end']:.1f}s] {s['text']}"
            for s in st.session_state.transcript_segments
        )
        st.download_button(
            "📥 Download Transcript",
            full_text,
            file_name="live_transcript.txt",
            mime="text/plain",
            use_container_width=True
        )


if __name__ == "__main__":
    main()
