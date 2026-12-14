import os
import zipfile

source_dir = r"c:\Users\01roh\Downloads\tess_new"
zip_path = os.path.join(source_dir, "tess_project.zip")

exclude_dirs = {
    '.git', '.github', '.venv', '.pytest_cache', '__pycache__', 
    'node_modules', 'logs', 'screenshots', 'vector_db', 
    'workspace', 'data', 'tess_terminal_pro.egg-info'
}

exclude_files = {
    '.env', '.DS_Store', 'flake8_report.txt', 'vulture_report.txt',
    'network_log.txt', 'rogue_output.txt', 'flake8_bugs.txt',
    'review_20260514_012818.md', 'mock_document.txt', 'tess_project.zip'
}

def should_exclude_dir(dir_name):
    return dir_name in exclude_dirs

def should_exclude_file(file_name):
    if file_name in exclude_files:
        return True
    if file_name.endswith('.zip') or file_name.endswith('.pyc') or file_name.endswith('.pyo'):
        return True
    return False

print("Starting to zip project...")
count = 0
with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
    for root, dirs, files in os.walk(source_dir):
        # Modify dirs in-place to prevent os.walk from visiting excluded directories
        dirs[:] = [d for d in dirs if not should_exclude_dir(d)]
        
        for file in files:
            if should_exclude_file(file):
                continue
            full_path = os.path.join(root, file)
            rel_path = os.path.relpath(full_path, source_dir)
            zipf.write(full_path, rel_path)
            count += 1

print(f"Successfully zipped {count} files!")
print(f"Archive created at: {zip_path}")
