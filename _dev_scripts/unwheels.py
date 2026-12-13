import os, zipfile, glob, shutil, sys

wheels = r'G:\Coding\Yukinoww\_wheels'
libs = r'G:\Coding\Yukinoww\libs'
os.makedirs(libs, exist_ok=True)

for whl in sorted(glob.glob(os.path.join(wheels, '*.whl'))):
    name = os.path.basename(whl)
    try:
        with zipfile.ZipFile(whl) as z:
            z.extractall(libs)
        print('extracted', name)
    except Exception as e:
        print('FAIL', name, type(e).__name__, str(e)[:120])

print('--- libs top ---')
for d in sorted(os.listdir(libs)):
    print(' ', d)
