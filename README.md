# AniDub - Anime Dubbing Pipeline

A Python-based software for dubbing anime from Japanese to English. The pipeline extracts English subtitles from video files, generates English voice-over using Text-to-Speech (TTS), and mixes it with the original Japanese audio (vocals reduced by 50%).

## Features

- **Automated Pipeline**: Complete end-to-end dubbing workflow
- **Smart Resume**: Continue from where you left off with checkpoint system
- **Parallel TTS**: Faster processing with batch TTS generation
- **Progress Tracking**: Real-time progress updates with percentage and ETA
- **Quiet Mode**: Minimal logging for better performance
- **Flexible Output**: Custom output directories and step skipping

## Requirements

- **Python 3.12** (3.8-3.12 supported, 3.13+ not compatible with pydub)
- **FFmpeg** (must be installed and in PATH)

### Python Version Note

This project requires **Python 3.12** because the `pydub` library depends on `audioop`, which was removed in Python 3.13+.

To install Python 3.12 using pyenv-win (Windows):
```powershell
# Install pyenv-win first, then:
pyenv install 3.12.8
pyenv global 3.12.8
```

## Installation

1. **Install FFmpeg**:
   - **Windows**: Download from https://www.gyan.dev/ffmpeg/builds/ or use `choco install ffmpeg`
   - **macOS**: `brew install ffmpeg`
   - **Linux**: `sudo apt install ffmpeg`

2. **Create virtual environment with Python 3.12**:
   ```bash
   python -m venv venv
   ```

3. **Activate virtual environment**:
   - Windows: `venv\Scripts\activate`
   - macOS/Linux: `source venv/bin/activate`

4. **Install Python dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

## Usage

### Basic Usage

```bash
# Run the full pipeline
python main.py /path/to/anime/folder

# Or with venv Python
venv\Scripts\python.exe main.py C:\anime\folder
```

### Command Line Options

| Option | Short | Description |
|--------|-------|-------------|
| `--output` | `-o` | Output directory for dubbed files |
| `--log-dir` | `-l` | Directory for log files |
| `--skip-tts` | | Skip TTS generation (use existing dub audio) |
| `--verbose` | `-v` | Enable verbose debug logging |
| `--quiet` | `-q` | Minimal logging for better performance |
| `--resume` | `-r` | Resume from last checkpoint (skip completed steps) |
| `--status-interval` | | Status update interval in seconds (default: 10) |

### Examples

```bash
# Basic - process anime folder
python main.py C:/anime/episode1

# With custom output
python main.py C:/anime/folder --output C:/output

# Quiet mode (recommended for better performance)
python main.py C:/anime/folder --quiet

# Resume interrupted processing
python main.py C:/anime/folder --resume

# Skip TTS (use existing dub files from previous run)
python main.py C:/anime/folder --skip-tts

# Combine options for best experience
python main.py C:/anime/folder --quiet --resume

# Verbose mode (see all debug messages)
python main.py C:/anime/folder --verbose
```

## How It Works

### Pipeline Steps

1. **Step 1: Scan Videos**
   - Scans input directory for video files
   - Supports: MKV, MP4, AVI, MOV, WMV, FLV, WebM
   - Returns list of video files with metadata

2. **Step 2: Extract Subtitles**
   - Uses FFprobe to find subtitle streams
   - Identifies English subtitles by language code
   - Extracts using FFmpeg to SRT format

3. **Step 3: Save Subtitles**
   - Creates `subtitles/` folder in input directory
   - Copies all subtitle files to the folder
   - Standardizes naming

4. **Step 4: Generate Dub (TTS)**
   - Parses SRT subtitle file
   - Uses Edge TTS to generate speech audio (parallel processing)
   - Adds silence in gaps where there's no dialogue
   - **Checkpoint system**: Saves progress every 10 segments
   - **Resume support**: Can continue from last checkpoint

5. **Step 5: Mix Audio**
   - Extracts Japanese audio from video
   - Reduces Japanese vocals by 50% (volume)
   - Mixes with English dub audio using pydub overlay
   - Output: MP3 with English dub over reduced Japanese audio

### Audio Mixing

The final output combines:
- **English dub**: Full volume TTS-generated speech
- **Japanese audio**: Reduced to 50% volume (preserves music, SFX, ambiance)

## Project Structure

```
anidub/
├── main.py                      # Main entry point - orchestrates pipeline
├── logger_utils.py              # Logging utility with colored console output
├── requirements.txt             # Python dependencies (pydub, edge-tts)
├── README.md                    # This documentation
├── step1_scan_videos.py         # Step 1: Scan for video files
├── step2_extract_subtitles.py   # Step 2: Extract English subtitles
├── step3_save_subtitles.py      # Step 3: Organize subtitles to folder
├── step4_generate_dub.py        # Step 4: Generate TTS English audio
└── step5_mix_audio.py           # Step 5: Mix Japanese + English audio
```

## Output Directory Structure

After running the pipeline:

```
input_folder/
├── video.mkv
├── subtitles/                   # Extracted subtitle files
│   ├── video.srt
│   └── video_english.srt
└── ...

output_folder/                   # Created by pipeline
├── .checkpoint.json             # Resume checkpoint data
├── dub_audio/                   # Generated TTS audio
│   ├── video_dub.mp3           # Final English dub
│   └── temp_tts/               # Temporary TTS segments
└── video_name/
    └── video_japanese_audio.mp3  # Original Japanese audio
```

## Performance Tips

1. **Use Quiet Mode** (`--quiet`): Reduces logging overhead significantly
2. **Use Resume** (`--resume`): Continue from interruptions without restarting
3. **Run in Background**: The pipeline can take 10-20+ minutes for a 24-minute episode
4. **Checkpoints**: Progress is saved every 10 TTS segments in `.tts_checkpoint.json`

## Troubleshooting

### FFmpeg not found
- Ensure FFmpeg is installed and in your system PATH
- Verify with: `ffmpeg -version`

### pydub ImportError
- Make sure you're using Python 3.8-3.12 (not 3.13+)
- Recreate venv with Python 3.12

### No English subtitles found
- Check if the video has embedded subtitles
- Verify the subtitle language is marked as 'eng'

### TTS generation fails
- Ensure edge-tts is installed: `pip install edge-tts`
- Check internet connection (edge-tts requires online synthesis)

### Pipeline runs too slowly
- Use `--quiet` flag for minimal logging
- Consider using a local TTS engine (like Coqui TTS or Piper) for offline processing

## Technical Architecture

### Why Edge TTS?
- **Free**: No API costs or keys required
- **High quality**: Neural voices are much better than older TTS
- **No setup**: Works out of the box with pip install
- **Internet required**: Streams audio from Microsoft's servers

### Why 50% Volume Reduction?
- Simple volume reduction preserves all frequencies (music, SFX, ambiance)
- True vocal separation requires AI models (Spleeter, Demucs) which need GPU
- 50% reduction makes English clearly audible while keeping Japanese background

### Checkpoint System
The pipeline saves progress at multiple levels:
- **Pipeline checkpoint** (.checkpoint.json): Saves step completion status
- **TTS checkpoint** (.tts_checkpoint.json): Saves processed subtitle segments

This allows resuming from:
1. Any failed pipeline step
2. Any individual TTS segment within step 4

### Parallel Processing
- Step 4 generates TTS in batches of 10 for speed
- Each batch is processed concurrently using asyncio
- Checkpoint saves after each batch

## Configuration

### Environment Variables
None required - all configuration via command-line arguments.

### Voice Selection
Default voice is `en-US-AriaNeural`. To use different voice:
```python
# In step4_generate_dub.py, change the voice parameter:
voice = "en-US-GuyNeural"  # Male voice
voice = "en-IE-EmilyNeural"  # Irish female voice
```

See available voices: https://docs.microsoft.com/en-us/azure/cognitive-services/speech-service/language-support?tabs=tts

## License

MIT License