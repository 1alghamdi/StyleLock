"""Writes version_info.txt (Windows file properties) from stylelock/__init__.py."""
import os, re
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
v = re.search(r'"(.+?)"', open(os.path.join(root, "stylelock", "__init__.py")).read()).group(1)
t = tuple(int(x) for x in (v.split(".") + ["0"] * 4)[:4])
open(os.path.join(root, "build_win", "version_info.txt"), "w").write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('CompanyName', 'Ali Alghamdi'), StringStruct('FileDescription', 'StyleLock'),
    StringStruct('FileVersion', '{v}'), StringStruct('ProductName', 'StyleLock'),
    StringStruct('ProductVersion', '{v}'), StringStruct('LegalCopyright', 'Developed by Ali Alghamdi')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""")
open(os.path.join(root, "build_win", "VERSION"), "w").write(v)
print(v)
