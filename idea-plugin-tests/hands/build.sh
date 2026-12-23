#!/usr/bin/env bash
# Builds hands.jar. HOGHM_IDE and HOGHM_WRAP as for run.sh; from a copy on a Windows drive.
set -euo pipefail  # a failed build must not leave an old jar behind
cd "$(dirname "$0")"; mkdir -p out; rm -f hands.jar
"${HOGHM_WRAP:-env}" "$HOGHM_IDE\\jbr\\bin\\javac.exe" -J-Xmx400m -J-XX:+UseSerialGC --release 21 -encoding UTF-8 -nowarn -cp "$HOGHM_IDE\\lib\\*;$HOGHM_IDE\\lib\\modules\\*" -d "$(wslpath -w out)" "$(wslpath -w Hands.java)"
python3 -I -c "
import zipfile
from pathlib import Path
with zipfile.ZipFile('hands.jar','w') as z:
    z.write('plugin.xml','META-INF/plugin.xml')
    for f in Path('out').rglob('*.class'): z.write(f,f.relative_to('out').as_posix())"
