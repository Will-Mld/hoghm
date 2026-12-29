#!/usr/bin/env bash
# A beginner's first hour: a throwaway IDEA where the plugin was just installed (empty Hoghm home, almost empty project, real Hoghm, real agents of this PC's user),
# and an agent of another maker (Grok) that gets one wish and no explanation. It has only panel.py: look, press, choose, type. Read EVID/grok.jsonl and steps.log afterwards.
# Usage: ./beginner.sh ZIP [MINUTES]     HOGHM_IDE, HOGHM_PYW, HOGHM_WRAP as for run.sh; GROK = Windows path of grok.exe. The sign-ins of the user are used where they are, never copied.
set -uo pipefail
cd "$(dirname "$0")"
IDEW=${HOGHM_IDE:?}; IDE=$(wslpath -u "$IDEW"); WJ=${HOGHM_WRAP:-env}; PYW=${HOGHM_PYW:?}; GROK=${GROK:?}
AIR=${AIR:-off}; PROBE=${PROBE:-off}; DEMO=${DEMO:-}  # DEMO=structure: one of ../demo-projects is open, and the wish is to play it; AIR=on: with JetBrains Air and the helper hands/, everything in this test's own user folder. PROBE=on: only opens the IDEA, without Grok
ZIP=$1; MIN=${2:-30}; STAMP=$(date +%Y%m%d-%H%M%S); MCP=off
FLOWW=$(wslpath -w "$(cd .. && pwd)")
WTEMP=$(cd /mnt/c && cmd.exe /c 'echo %TEMP%' | tr -d '\r'); ENVW="$WTEMP\\hoghm-win-$STAMP"; ENV=$(wslpath -u "$ENVW"); F=${ENVW//\\//}
UHOME=$(wslpath -u "$(cd /mnt/c && cmd.exe /c 'echo %USERPROFILE%' | tr -d '\r')")
PRODUCT=$(grep -o '"dataDirectoryName": "[^"]*' "$IDE/product-info.json" | sed 's/.*"//' | head -1)
EVID=$PWD/evidence/beginner-$STAMP
mkdir -p "$ENV"/{config/options,system,plugins,log,home,proj/first,tmp,grok/desk} "$EVID"
echo "plugin: $ZIP"; echo "folder: $ENVW"; echo "evidence: $EVID"
python3 -I -c "import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$ZIP" "$ENV/plugins"
PLUGINS=$ENV/plugins; SYSTEM=$ENV/system; JB="JetBrains\\$PRODUCT"
if [ "$AIR" = on ]; then  # the folders as on a real PC, because Hoghm looks for Air's programs there
  PLUGINS=$ENV/home/AppData/Roaming/JetBrains/$PRODUCT/plugins; SYSTEM=$ENV/home/AppData/Local/JetBrains/$PRODUCT  # IDEA's launcher makes APPDATA and LOCALAPPDATA from USERPROFILE
  mkdir -p "$PLUGINS" "$SYSTEM/acp-agents" "$ENV/home/.jetbrains" "$ENV/hands"
  mv "$ENV/plugins/"* "$PLUGINS/"; mkdir -p "$PLUGINS/hands/lib"; cp hands/hands.jar "$PLUGINS/hands/lib/"
  cp -r "${AGENTS:?a copy of the acp-agents folder with codex-acp}/." "$SYSTEM/acp-agents/"
  printf '<application>\n  <component name="AcpAgentSettings">\n    <option name="agent_auth"><map><entry key="acp.registry.codex-acp" value="MANAGED_EXTERNALLY" /></map></option>\n  </component>\n</application>\n' > "$ENV/config/options/acpAgents.xml"  # Codex uses its own sign-in, as in the user's Air
fi
if [ -n "$DEMO" ]; then cp -r "../demo-projects/$DEMO/." "$ENV/proj/first/"; else echo "My first project." > "$ENV/proj/first/README.md"; fi
WATCH="$UHOME/AppData/Roaming/JetBrains/$PRODUCT"
snapshot() { find "$WATCH" -maxdepth 2 -printf '%P|%s|%T@\n' 2>/dev/null | sort; }
snapshot > "$ENV/before.txt"
OFF="org.jetbrains.completion.full.line com.intellij.searcheverywhere.ml org.intellij.qodana org.jetbrains.kotlin com.intellij.spring com.intellij.spring.boot com.intellij.spring.boot.initializr com.intellij.javaee com.intellij.javaee.el org.jetbrains.plugins.github org.jetbrains.plugins.gitlab
 com.intellij.air JavaScript AngularJS org.jetbrains.plugins.vue com.intellij.react Docker com.intellij.grid com.intellij.compose intellij.ktor com.intellij.microservices.jvm com.intellij.microservices.ui com.intellij.swagger com.jetbrains.restClient
 com.jetbrains.remoteDevServer com.jetbrains.remoteDevelopment com.jetbrains.station training intellij.indexing.shared.core com.intellij.liquibase com.intellij.thymeleaf org.jetbrains.plugins.javaFX com.intellij.diagram com.intellij.mermaid Git4Idea
 org.jetbrains.plugins.gradle org.jetbrains.idea.maven org.jetbrains.idea.gradle.dsl com.intellij.gradle com.android.tools.gradle.dcl org.intellij.groovy org.intellij.groovy.live.templates com.intellij.groovy.scripting tanvd.grazi com.intellij.css
 JUnit TestNG-J Coverage intellij.coverageMcp intellij.debuggerMcp com.intellij.java-i18n com.jetbrains.sh org.toml.lang com.intellij.copyright XPathView intellij.webp intellij.vitejs intellij.webpack intellij.prettierJS intellij.javascript.eslint
 JSIntentionPowerPack jshint tslint com.intellij.stylelint org.intellij.plugins.postcss com.intellij.plugins.webcomponents JavaScriptDebugger com.intellij.chromeConnect com.intellij.platform.charts org.jetbrains.security.package-checker com.intellij.settingsSync
 com.intellij.ja com.intellij.ko com.intellij.zh com.intellij.plugins.eclipsekeymap com.intellij.plugins.netbeanskeymap com.intellij.plugins.visualstudiokeymap org.jetbrains.idea.eclipse ByteCodeViewer org.jetbrains.java.decompiler
 intellij.java.aetherDependencyResolver.plugin com.intellij.dev com.intellij.platform.ssh com.intellij.modules.asyncProfiler HtmlTools"
if [ "$AIR" = on ]; then OFF=$(printf '%s\n' $OFF | grep -v -x -E 'com.intellij.air|JavaScript|Git4Idea|com.intellij.platform.charts|com.intellij.platform.ssh|com.jetbrains.sh|com.intellij.mermaid|com.intellij.diagram'); else OFF="$OFF com.intellij.mcpServer"; fi
printf '%s\n' $OFF > "$ENV/config/disabled_plugins.txt"
printf 'idea.config.path=%s/config\nidea.system.path=%s\nidea.plugins.path=%s\nidea.log.path=%s/log\n' "$F" "$F${SYSTEM#"$ENV"}" "$F${PLUGINS#"$ENV"}" "$F" > "$ENV/idea.properties"
# JCEF off: with it the IDEA died after 45 s with "insufficient memory"; all together stays under 2 GB
printf '%s\n' -Xmx640m -XX:MaxDirectMemorySize=128m -XX:+UseSerialGC -XX:TieredStopAtLevel=1 -XX:ReservedCodeCacheSize=120m -Dide.browser.jcef.enabled=false -Dhoghm.outside=on -Dide.ui.native.file.chooser=false -Dide.win.file.chooser.native=false \
  "-Duser.home=$ENVW\\home" -Didea.trust.all.projects=true -Djb.consents.confirmation.enabled=false -Didea.initially.ask.config=never > "$ENV/idea.vmoptions"
printf '%s\r\n' '@echo off' 'setlocal' 'set "E=%~dp0"' 'set "IDEA_PROPERTIES=%E%idea.properties"' 'set "IDEA_VM_OPTIONS=%E%idea.vmoptions"' 'set "HOGHM_HOME=%E%home\.hoghm"' 'set "TMP=%E%tmp"' 'set "TEMP=%E%tmp"' \
  "\"$IDEW\\bin\\idea64.exe\" \"%E%proj\\first\"" > "$ENV/run.cmd"
if [ "$AIR" = on ]; then  # its own user folder; Codex's sign-in is used where it is (CODEX_HOME), nothing of it is copied
  sed -i 's/-Xmx640m/-Xmx800m/; s/CodeCacheSize=120m/CodeCacheSize=240m/' "$ENV/idea.vmoptions"; printf '%s\n' "-Dhoghm.hands=$ENVW\\hands" >> "$ENV/idea.vmoptions"
  printf '%s\r\n' '@echo off' 'setlocal' 'set "E=%~dp0"' 'set "IDEA_PROPERTIES=%E%idea.properties"' 'set "IDEA_VM_OPTIONS=%E%idea.vmoptions"' 'set "TMP=%E%tmp"' 'set "TEMP=%E%tmp"' \
    'set "USERPROFILE=%E%home"' 'set "HOME=%E%home"' 'set "APPDATA=%E%home\AppData\Roaming"' 'set "LOCALAPPDATA=%E%home\AppData\Local"' "set \"CODEX_HOME=${CODEX:?the Windows folder of the Codex sign-in for the test}\"" \
    ':open' "\"$IDEW\\bin\\idea64.exe\" \"%E%proj\\first\"" 'if exist "%E%hands\again" (del "%E%hands\again" & goto open)' > "$ENV/run.cmd"
fi
stop() {  # only this tour's own processes: their command line names its folder
  "$WJ" powershell.exe -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { \$_.CommandLine -like '*hoghm-win-$STAMP*' -and \$_.CommandLine -notlike '*Get-CimInstance*' } | ForEach-Object { 'STOPPED ' + \$_.Name + ' ' + \$_.ProcessId; Stop-Process -Id \$_.ProcessId -Force -ErrorAction SilentlyContinue }" | tr -d '\r' >> "$EVID/stopped.txt"
}
start() { (timeout 3600 "$WJ" cmd.exe /c "$ENVW\\run.cmd" >> "$ENV/console.txt" 2>&1 &); }
cp beginner_panel.py "$ENV/grok/desk/panel.py"
python3 -c "import json,sys; e,f=sys.argv[1:]; print(json.dumps({'tools': f+'\\\\tools', 'home': e+'\\\\home\\\\.hoghm', 'project': 'first'}))" "$ENVW" "$FLOWW" > "$ENV/grok/desk/panel.json"
cat > "$ENV/grok/wish.txt" <<'WISH'
IntelliJ IDEA is open on this PC, and the plugin "Hoghm" was just installed in it. You have never used it.

Use it to build and run a small workflow with two agents: the first writes a haiku about winter into a file, the second reviews it. The workflow should run to its end.

Your eyes and hands are the program panel.py in this folder (python panel.py look). Find out yourself how the plugin works, from what it shows and says. Use only panel.py, one plain call per command (no loops or scripts: they are refused and end the test); don't look for other files on this PC. If something needs a person, say what and go on as well as you can.

At the end write a short honest report: what you did, whether the workflow ran, where you were unsure or stuck, what you understood wrongly at first, and what would have helped a beginner.
WISH
[ -z "$DEMO" ] || cat > "$ENV/grok/wish.txt" <<'WISH'
IntelliJ IDEA is open on this PC with a small Java project, and the plugin "Hoghm" was just installed in it. You have never used it. The project is a demo of this plugin.

Play the demo in the Hoghm window to its end. Find out what was wrong in the Java code, how this was found, and how it was corrected.

Your eyes and hands are the program panel.py in this folder (python panel.py look). Find out yourself how the plugin works, from what it shows and says. Use only panel.py, one plain call per command (no loops or scripts: they are refused and end the test); don't look for other files on this PC.

At the end write a short honest report: what the demo showed, in your own words; what exactly was wrong in the code and who found it; what you would use this for in your own project and how you would switch it on there; where you were unsure or stuck; which words you didn't understand.
WISH
if [ "$AIR" = on ]; then
  cp beginner_hands.py "$ENV/grok/desk/idea.py"; rm "$ENV/grok/desk/panel.py" "$ENV/grok/desk/panel.json"
  sed -i 's/panel\.py look/idea.py screen/; s/panel\.py/idea.py/g; s/"Hoghm" was just installed in it\./"Hoghm" was just installed in it. JetBrains Air (AI chats inside IDEA) is there too. You are the user here: you may allow what your workflow needs. If a chat asks for an AI provider, choose ChatGPT Pro (it is signed in already). Never accept licence terms, install another agent, sign in or buy something: report it instead. Notifications of IDEA itself can be closed./' "$ENV/grok/wish.txt"
fi
start
for i in $(seq 90); do ls "$ENV/home/.hoghm/outside/"ide-*.json >/dev/null 2>&1 && break; sleep 2; done; sleep 15
[ "$PROBE" = on ] && { echo "open: $ENVW"; exit 0; }
printf '%s\r\n' '@echo off' "cd /d $ENVW\\grok\\desk" "set \"PATH=$PYW;%PATH%\"" \
  "\"$GROK\" --prompt-file ..\\wish.txt --no-memory --disable-web-search --permission-mode dontAsk --allow \"Bash(python $([ "$AIR" = on ] && echo idea || echo panel).py*)\" --tools run_terminal_cmd,read_file --max-turns 120 --output-format streaming-messages-json" > "$ENV/grok/go.cmd"
timeout $((MIN*60)) "$WJ" cmd.exe /c "$ENVW\\grok\\go.cmd" > "$EVID/grok.jsonl" 2> "$EVID/grok.err"; echo "Grok ended with $?"
stop
snapshot > "$ENV/after.txt"; diff -q "$ENV/before.txt" "$ENV/after.txt" >/dev/null && echo "PASS the user's IDEA settings are unchanged" || echo "NOTE the user's IDEA settings folder changed (the user's IDEA may be open)"
cp "$ENV/grok/steps.log" "$ENV/log/idea.log" "$ENV/console.txt" "$EVID/" 2>/dev/null; cp "$ENV"/grok/desk/picture-*.png "$EVID/" 2>/dev/null; cp -r "$ENV/proj/first" "$EVID/project" 2>/dev/null
echo "kept: $ENVW"
