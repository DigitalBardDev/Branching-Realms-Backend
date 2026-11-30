from PyInstaller.utils.hooks import copy_metadata, collect_data_files

# Grab package metadata (for importlib.metadata.version)
meta = copy_metadata('cmudict')

# Grab actual .dict file (used by textstat)
data = collect_data_files('cmudict')

# Combine both
datas = meta + data
