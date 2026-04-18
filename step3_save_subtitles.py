"""
Step 3: Save and organize subtitles.

This module consolidates extracted subtitle files into a organized structure:
1. Creates 'subtitles' folder in the input directory
2. Finds all extracted subtitle files
3. Copies them to the subtitles folder with standardized naming

This ensures all subtitle files are in one place for the TTS generation step.

Functions:
- create_subtitles_folder(): Create subtitles directory
- find_subtitle_files(): Find all subtitle files in directory
- organize_subtitles(): Main function - organize all subtitles
"""
import shutil
from pathlib import Path
from typing import List, Dict, Optional
from logger_utils import get_logger


# Standard subtitle formats
SUBTITLE_FORMATS = ['.srt', '.ass', '.ssa', '.vtt', '.sub']


def create_subtitles_folder(base_dir: str) -> Path:
    """
    Create a 'subtitles' folder in the specified directory.
    
    Args:
        base_dir: The base directory where the subtitles folder will be created.
    
    Returns:
        Path to the created subtitles folder.
    """
    logger = get_logger("AniDub-Step3")
    logger.debug(f"Creating subtitles folder in: {base_dir}")
    
    subtitles_dir = Path(base_dir) / "subtitles"
    subtitles_dir.mkdir(parents=True, exist_ok=True)
    
    logger.info(f"Created subtitles folder: {subtitles_dir}")
    return subtitles_dir


def find_extracted_subtitles(base_dir: str) -> List[Path]:
    """
    Find all subtitle files in the directory (including subdirectories).
    
    What: Searches recursively for all subtitle files.
    
    Why: After step 2 extraction, subtitles might be scattered across
    multiple folders (one per video). We need to find all of them
    to consolidate into one location.
    
    How it works:
    1. Use glob patterns to find .srt, .ass, .ssa, .vtt, .sub files
    2. Search recursively with **/* pattern
    3. Remove duplicates and return sorted list
    
    Searches for subtitle files in:
    - The base directory
    - Any subdirectories named with _subtitles suffix
    
    Args:
        base_dir: The base directory to search.
    
    Returns:
        List of paths to subtitle files.
    """
    logger = get_logger("AniDub-Step3")
    logger.step("FIND_EXTRACTED_SUBTITLES", f"Searching in: {base_dir}")
    
    base_path = Path(base_dir)
    subtitle_files = []
    
    # Search patterns
    search_patterns = ['**/*.srt', '**/*.ass', '**/*.ssa', '**/*.vtt', '**/*.sub']
    
    for pattern in search_patterns:
        found = list(base_path.glob(pattern))
        subtitle_files.extend(found)
    
    # Remove duplicates and sort
    subtitle_files = sorted(set(subtitle_files))
    
    logger.info(f"Found {len(subtitle_files)} subtitle file(s)")
    
    for sub_file in subtitle_files:
        logger.debug(f"  Found: {sub_file.relative_to(base_path)}")
    
    return subtitle_files


def copy_subtitle_to_folder(subtitle_path: str, dest_folder: str, new_name: str = None) -> str:
    """
    Copy a subtitle file to the destination folder with optional rename.
    
    Args:
        subtitle_path: Path to the source subtitle file.
        dest_folder: Destination folder path.
        new_name: Optional new filename (without extension).
    
    Returns:
        Path to the copied file.
    """
    logger = get_logger("AniDub-Step3")
    
    src_path = Path(subtitle_path)
    dest_path = Path(dest_folder)
    
    # Determine destination filename
    if new_name:
        dest_file = dest_path / f"{new_name}{src_path.suffix}"
    else:
        dest_file = dest_path / src_path.name
    
    # Handle duplicates
    counter = 1
    original_stem = dest_file.stem
    while dest_file.exists():
        dest_file = dest_path / f"{original_stem}_{counter}{src_path.suffix}"
        counter += 1
    
    # Copy the file
    shutil.copy2(src_path, dest_file)
    logger.debug(f"Copied: {src_path.name} -> {dest_file.name}")
    
    return str(dest_file)


def organize_subtitles(base_dir: str, subtitles_dir: str = None) -> List[str]:
    """
    Organize all extracted subtitles into a single 'subtitles' folder.
    
    Main function that consolidates subtitles from various locations into one folder.
    
    Args:
        base_dir: The base directory containing video files and extracted subtitles.
        subtitles_dir: Optional custom subtitles folder path. 
                       If None, creates 'subtitles' in base_dir.
    
    Returns:
        List of paths to organized subtitle files.
    
    Flow:
        1. Create or use the subtitles folder
        2. Find all subtitle files in the base directory
        3. Copy each subtitle file to the subtitles folder
        4. Return list of organized subtitle paths
    """
    logger = get_logger("AniDub-Step3")
    logger.step("ORGANIZE_SUBTITLES", f"Base directory: {base_dir}")
    
    base_path = Path(base_dir)
    
    # Step 3.1: Create or verify subtitles folder
    logger.debug("Step 3.1: Creating/verifying subtitles folder")
    if subtitles_dir:
        subtitles_path = Path(subtitles_dir)
    else:
        subtitles_path = base_path / "subtitles"
    
    subtitles_path.mkdir(parents=True, exist_ok=True)
    logger.info(f"Subtitles folder: {subtitles_path}")
    
    # Step 3.2: Find all subtitle files
    logger.debug("Step 3.2: Finding subtitle files")
    subtitle_files = find_extracted_subtitles(str(base_path))
    
    if not subtitle_files:
        logger.warning("No subtitle files found to organize")
        return []
    
    # Step 3.3: Copy subtitles to the folder
    logger.debug("Step 3.3: Copying subtitles to folder")
    organized_files = []
    
    for sub_file in subtitle_files:
        # Determine new name based on video filename
        # Remove any _english or _subtitles suffix
        original_name = sub_file.stem
        new_name = original_name.replace('_english', '').replace('_subtitles', '')
        
        try:
            copied_path = copy_subtitle_to_folder(
                str(sub_file),
                str(subtitles_path),
                new_name
            )
            organized_files.append(copied_path)
            logger.info(f"  Organized: {sub_file.name} -> {Path(copied_path).name}")
        except Exception as e:
            logger.error(f"  Failed to copy {sub_file.name}: {e}")
    
    # Step 3.4: Clean up original subtitle folders if empty
    logger.debug("Step 3.4: Cleaning up empty subtitle folders")
    cleanup_old_subtitle_folders(str(base_path))
    
    logger.info(f"Organized {len(organized_files)} subtitle file(s)")
    return organized_files


def cleanup_old_subtitle_folders(base_dir: str):
    """
    Remove empty subtitle extraction folders.
    
    Args:
        base_dir: Base directory to clean.
    """
    logger = get_logger("AniDub-Step3")
    logger.debug("Cleaning up old subtitle folders")
    
    base_path = Path(base_dir)
    
    for item in base_path.iterdir():
        if item.is_dir() and '_subtitles' in item.name:
            # Check if folder is empty
            if not any(item.iterdir()):
                try:
                    item.rmdir()
                    logger.debug(f"Removed empty folder: {item.name}")
                except Exception as e:
                    logger.warning(f"Could not remove folder {item.name}: {e}")


def get_subtitle_info(subtitle_path: str) -> Dict[str, any]:
    """
    Get information about a subtitle file.
    
    Args:
        subtitle_path: Path to the subtitle file.
    
    Returns:
        Dictionary with subtitle info (format, size, duration estimate).
    """
    logger = get_logger("AniDub-Step3")
    logger.debug(f"Getting info for: {subtitle_path}")
    
    path = Path(subtitle_path)
    
    if not path.exists():
        logger.error(f"Subtitle file not found: {subtitle_path}")
        raise FileNotFoundError(f"Subtitle not found: {subtitle_path}")
    
    # Basic info
    info = {
        'path': str(path.absolute()),
        'filename': path.name,
        'format': path.suffix.lower(),
        'size': path.stat().st_size,
        'size_kb': round(path.stat().st_size / 1024, 2)
    }
    
    # Try to count subtitle entries
    try:
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
            # Count lines that look like subtitle numbers
            import re
            entries = re.findall(r'^\d+$', content, re.MULTILINE)
            info['entry_count'] = len(entries)
    except Exception as e:
        logger.warning(f"Could not read subtitle entries: {e}")
        info['entry_count'] = 0
    
    logger.debug(f"Subtitle info: {info}")
    return info


if __name__ == "__main__":
    # Test the module
    import sys
    
    if len(sys.argv) > 1:
        test_dir = sys.argv[1]
    else:
        test_dir = "."
    
    logger = get_logger("AniDub-Test")
    logger.info(f"Testing organize_subtitles with directory: {test_dir}")
    
    try:
        organized = organize_subtitles(test_dir)
        print(f"\nOrganized {len(organized)} subtitle file(s):")
        for sub in organized:
            print(f"  - {Path(sub).name}")
    except Exception as e:
        logger.error(f"Error: {e}")