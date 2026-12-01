"""Streamlit UI for Audio Transcriber."""

import streamlit as st
from pathlib import Path
import tempfile
import time

import hardware_utils
from audio_utils import prepared_audio
from transcriber import FORMATTERS, load_model, segments_to_text, transcribe_audio, unused_path

# Hardware does not change between reruns; without caching, every widget
# interaction ran nvidia-smi twice.
get_gpu_info = st.cache_resource(hardware_utils.get_gpu_info)
get_cpu_info = st.cache_resource(hardware_utils.get_cpu_info)
get_ram_gb = st.cache_resource(hardware_utils.get_ram_gb)
recommend_settings = st.cache_resource(hardware_utils.recommend_settings)


# Page config
st.set_page_config(
    page_title="Audio Transcriber",
    page_icon="🎙️",
    layout="wide"
)

# Custom CSS
st.markdown("""
<style>
    .stProgress > div > div > div > div {
        background-color: #4CAF50;
    }
    .hardware-box {
        background-color: #1E1E1E;
        padding: 15px;
        border-radius: 10px;
        margin: 10px 0;
    }
    .recommendation-box {
        background-color: #2D4A3E;
        padding: 15px;
        border-radius: 10px;
        margin: 10px 0;
        border-left: 4px solid #4CAF50;
    }
</style>
""", unsafe_allow_html=True)


def display_hardware_info():
    """Display hardware information in the sidebar."""
    gpu = get_gpu_info()
    cpu = get_cpu_info()
    ram = get_ram_gb()
    
    st.sidebar.markdown("### 🖥️ Hardware")
    
    if gpu["available"]:
        st.sidebar.success(f"**GPU:** {gpu['name']}")
        st.sidebar.info(f"**VRAM:** {gpu['vram_gb']} GB")
    else:
        st.sidebar.warning("**GPU:** Not detected")
    
    st.sidebar.markdown(f"""
    <div class="hardware-box">
        <div><strong>CPU:</strong> {cpu['name'][:30]}...</div>
        <div><strong>Cores:</strong> {cpu['cores']}</div>
        <div><strong>RAM:</strong> {ram} GB</div>
    </div>
    """, unsafe_allow_html=True)
    return gpu, cpu, ram


def get_model_options():
    """Return model options with descriptions."""
    return {
        "tiny": "⚡ Tiny - Fastest (~0.5GB VRAM)",
        "base": "🚀 Base - Fast (~0.5GB VRAM)",
        "small": "⚖️ Small - Balanced (~1GB VRAM)",
        "medium": "📊 Medium - Good quality (~2.5GB VRAM)",
        "large-v2": "🎯 Large v2 - High quality (VRAM not measured)",
        "large-v3": "🏆 Large v3 - Best quality (~5GB VRAM)",
    }


def transcribe_with_progress(model, audio_path, fast_mode, language, progress_bar, status_text):
    """Transcribe audio with visual progress updates."""
    status_text.text("🔄 Starting transcription...")

    def on_progress(done, total):
        progress_bar.progress(min(done / total, 1.0) if total > 0 else 0.0)
        status_text.text(f"🎙️ Transcribing... {done:.1f}s / {total:.1f}s")

    segments, info = transcribe_audio(
        model, audio_path, fast_mode=fast_mode, language=language, on_progress=on_progress
    )
    progress_bar.progress(1.0)
    status_text.text("✅ Transcription complete!")
    return segments, info


def main():
    # Header
    st.title("🎙️ Audio Transcriber")
    st.markdown("*Powered by Whisper AI*")
    st.markdown("---")
    
    # Sidebar - Hardware info
    gpu, cpu, ram = display_hardware_info()
    
    # Sidebar - Auto recommendation
    st.sidebar.markdown("---")
    rec = recommend_settings()
    
    st.sidebar.markdown("### 💡 Recommended")
    st.sidebar.markdown(f"""
    - **Model:** `{rec['model']}`
    - **Device:** `{rec['device'].upper()}`
    - **Mode:** `{'Fast' if rec['fast_mode'] else 'Quality'}`
    """)
    
    use_recommended = st.sidebar.button("🎯 Use Recommended Settings", use_container_width=True)
    
    # Main content - Two columns
    col1, col2 = st.columns([1, 1])
    
    with col1:
        st.markdown("### 📁 Input")
        
        # File upload
        uploaded_file = st.file_uploader(
            "Upload audio/video file",
            type=["mp4", "mkv", "mov", "avi", "webm", "wav", "mp3", "flac", "aac", "ogg", "m4a"],
            help="Supported formats: MP4, MKV, MOV, AVI, WebM, WAV, MP3, FLAC, AAC, OGG, M4A"
        )
        
        # Or select from input folder
        st.markdown("**Or select from input folder:**")
        input_dir = Path("input")
        if input_dir.exists():
            media_files = sorted([
                f.name for f in input_dir.iterdir()
                if f.suffix.lower() in {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wav", ".mp3", ".flac", ".aac", ".ogg", ".m4a"}
            ])
            if media_files:
                selected_file = st.selectbox("Select file", ["-- None --"] + media_files)
            else:
                selected_file = "-- None --"
                st.info("No media files in input/ folder")
        else:
            selected_file = "-- None --"
            st.warning("input/ folder not found")
    
    with col2:
        st.markdown("### ⚙️ Settings")
        
        model_options = get_model_options()
        
        # Initialize session state for settings
        if "model" not in st.session_state:
            st.session_state.model = rec["model"]
        if "device" not in st.session_state:
            st.session_state.device = rec["device"]
        if "fast_mode" not in st.session_state:
            st.session_state.fast_mode = rec["fast_mode"]
        
        # Apply recommended settings if button clicked
        if use_recommended:
            st.session_state.model = rec["model"]
            st.session_state.device = rec["device"]
            st.session_state.fast_mode = rec["fast_mode"]
            st.rerun()
        
        # Model selection
        model_choice = st.selectbox(
            "Model",
            options=list(model_options.keys()),
            format_func=lambda x: model_options[x],
            index=list(model_options.keys()).index(st.session_state.model),
            help="Larger models are more accurate but slower and need more VRAM"
        )
        
        # Device selection
        device_options = ["cuda", "cpu"] if gpu["available"] else ["cpu"]
        device_choice = st.selectbox(
            "Device",
            options=device_options,
            index=device_options.index(st.session_state.device) if st.session_state.device in device_options else 0,
            format_func=lambda x: "🎮 CUDA (GPU)" if x == "cuda" else "💻 CPU",
            help="GPU is much faster if available"
        )
        
        # Mode selection
        fast_mode = st.toggle(
            "⚡ Fast Mode (greedy decoding)",
            value=st.session_state.fast_mode,
            help="Faster but slightly less accurate"
        )
        
        language = st.text_input(
            "Language code (blank = auto-detect)", value="",
            help="e.g. en, hi, ta. Setting it skips detection and avoids misdetection"
        ).strip() or None

        # Compute type (auto based on device)
        compute_type = "float16" if device_choice == "cuda" else "int8"
        st.caption(f"Compute type: `{compute_type}`")
    
    st.markdown("---")
    
    # Transcribe button
    col_btn1, col_btn2, col_btn3 = st.columns([1, 2, 1])
    with col_btn2:
        transcribe_btn = st.button(
            "🎙️ Start Transcription",
            type="primary",
            use_container_width=True,
            disabled=(uploaded_file is None and selected_file == "-- None --")
        )
    
    # Progress and output area
    if transcribe_btn:
        # Determine input file
        if uploaded_file is not None:
            # Save uploaded file to temp location
            with tempfile.NamedTemporaryFile(delete=False, suffix=Path(uploaded_file.name).suffix) as tmp:
                tmp.write(uploaded_file.read())
                input_path = Path(tmp.name)
            output_name = Path(uploaded_file.name).stem
        else:
            input_path = input_dir / selected_file
            output_name = Path(selected_file).stem
        
        st.markdown("### 📊 Progress")
        
        # Progress indicators
        progress_bar = st.progress(0)
        status_text = st.empty()
        
        try:
            # Step 1: Load model
            status_text.text(f"🧠 Loading {model_choice} model...")
            progress_bar.progress(0.1)
            model = load_model(model_choice, device_choice, compute_type)
            progress_bar.progress(0.2)

            # Step 2: Process audio and transcribe
            status_text.text("🔊 Processing audio...")
            progress_bar.progress(0.3)
            with prepared_audio(input_path) as audio_path:
                progress_bar.progress(0.4)
                status_text.text("🎙️ Transcribing...")

                # Create a sub-progress for transcription
                transcription_progress = st.progress(0)
                transcription_status = st.empty()

                segments, info = transcribe_with_progress(
                    model, audio_path, fast_mode, language,
                    transcription_progress, transcription_status
                )
            
            progress_bar.progress(0.9)
            
            # Step 4: Generate output
            status_text.text("📝 Generating transcript...")
            text = segments_to_text(segments)
            
            # Save to file
            output_dir = Path("output")
            output_dir.mkdir(exist_ok=True)
            output_path = unused_path(output_dir / f"{output_name}.txt")
            with open(output_path, "w") as f:
                f.write(text)
            
            progress_bar.progress(1.0)
            status_text.text("✅ Complete!")
            
            # Success message
            st.success(f"✅ Transcript saved to `{output_path}`")
            
            # Display results
            st.markdown("### 📄 Transcript")
            
            # Stats
            col_stat1, col_stat2, col_stat3 = st.columns(3)
            with col_stat1:
                st.metric("Segments", len(segments))
            with col_stat2:
                if segments:
                    duration = segments[-1].end
                    st.metric("Duration", f"{duration:.1f}s")
            with col_stat3:
                st.metric("Words", sum(len(s.text.split()) for s in segments))
            st.caption(f"Language: `{info.language}` ({info.language_probability:.0%})")
            
            # Transcript text
            st.text_area("Transcript output", text, height=400, label_visibility="collapsed")
            
            # Download buttons, one per format
            for fmt_col, fmt in zip(st.columns(len(FORMATTERS)), FORMATTERS):
                with fmt_col:
                    st.download_button(
                        f"📥 Download .{fmt}",
                        FORMATTERS[fmt](segments),
                        file_name=f"{output_name}.{fmt}",
                        mime="text/plain",
                        use_container_width=True
                    )
            
        except Exception as e:
            st.error(f"❌ Error: {str(e)}")
            st.exception(e)
        
        finally:
            # Cleanup temp file if uploaded
            if uploaded_file is not None and input_path.exists():
                input_path.unlink()


if __name__ == "__main__":
    main()
