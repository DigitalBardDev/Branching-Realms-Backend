from PyInstaller.utils.hooks import copy_metadata, collect_data_files

# Include version metadata and JSON profanity dictionary
meta = copy_metadata('better_profanity')
data = collect_data_files('better_profanity')

# Combine both
datas = meta + data
