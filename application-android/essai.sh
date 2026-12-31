#!/bin/bash
# Essai automatique : l'application démarre, charge la carte et lit les lieux.
set -e
mkdir -p essai
adb install -r -g SmartGuide.apk
adb shell settings put secure location_mode 3
adb logcat -c
adb shell am start -W -n bj.smartguide/.MainActivity
for i in $(seq 1 60); do
  adb emu geo fix 2.3420 6.4170 > /dev/null
  adb logcat -d -s SmartGuide:I AndroidRuntime:E > essai/journal.txt
  grep -q "Voici les lieux proches\|charger la carte\|FATAL" essai/journal.txt && break
  sleep 4
done
sleep 45
adb exec-out screencap -p > essai/ecran.png
adb logcat -d -s SmartGuide:I AndroidRuntime:E python.stderr:W > essai/journal.txt
cat essai/journal.txt
! grep -q "FATAL\|ERREUR" essai/journal.txt
grep -q "dit : Bonjour" essai/journal.txt
# Sans réponse, elle doit passer au lieu suivant.
[ "$(grep -c "entendu" essai/journal.txt)" -ge 1 ]
