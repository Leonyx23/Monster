# KI-Verteilung für die nächsten Aufgaben (Stand 6.12.2026)

Claude (Hauptsitzung) plant, verteilt, prüft und führt alles aus, was Blender oder das Spiel direkt
verändert. Code in Blender läuft immer erst durch den Guard.

## Verfügbare KIs

| KI | Zugang | Kosten | Gut für |
|---|---|---|---|
| Claude Haiku 5.5 (Subagent) | sofort | wenig vom Claude-Limit | Tests laufen lassen, Suchen, kleine Änderungen, Nachprüfen |
| Claude Sonnet 5.5 (Subagent) | sofort | mittel | Code schreiben (Features, Blender-Skripte als Datei) |
| Claude Opus 5.5 (Subagent) | sofort | viel | eine Schlussprüfung des ganzen Projekts |
| OVHcloud AI Endpoints (Llama 3.3 70B) | ohne Schlüssel, getestet | kostenlos, 2 Anfragen/Min | deutsche Monster-Sprüche, Texte, Ideen |
| Groq / Google Gemini | Schlüssel nötig | kostenlos | mehr Tempo und Menge als OVHcloud, falls nötig |
| 3D-Generatoren (Tripo, Meshy, Hunyuan3D, Hyper3D) | Add-on „MCP for Blender“ muss in Blender laufen, plus Konto/Credits | teils kostenpflichtig | fertige texturierte Monster-Modelle |
| Codesign (IMG.LY) | nach Neustart der Claude-App | Login | Bilder, z. B. neues App-Icon |

Wichtig: Subagenten zählen auch zu deinem Claude-Limit, Haiku und Sonnet aber deutlich weniger
als die Hauptsitzung. Wirklich außerhalb des Limits laufen nur OVHcloud, Groq, Gemini und die 3D-Generatoren.

## Aufgaben und wer sie macht

| Aufgabe | Macht | Prüft |
|---|---|---|
| Spruch-Listen je Monster (Ersatz, wenn offline) | OVHcloud | Claude liest alle durch (familienfreundlich, Deutsch) |
| KI-Sprüche im Spiel (Sprechblase, Limit, Ersatzliste, Schalter) | Sonnet | Haiku: Tests; Claude: Diff + Browser |
| 8 Monster statt 4 (Reihenfolge, 2 Bosse, Tests anpassen) | Haiku | Tests |
| 4 Monster umbauen + 4 neue | Weg A: 3D-Generator / Weg B: Sonnet schreibt Blender-Skripte | Claude: Guard, Ausführen, Render ansehen, Größe < 1 MB |
| Neues App-Icon ohne Lila und ohne Text | Claude in Blender (oder Codesign) | Claude |
| Wissensgraph des Projekts (graphify) | lokal, ohne KI-Kosten | nach Installation |
| Hochladen auf GitHub | Claude, nach git-Installation | Seite im Browser öffnen |
| Schlussprüfung | Opus | Claude |
