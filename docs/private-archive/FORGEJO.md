# Forgejo als zweites Ziel für Vyvy AI (Beschluss des Eigentümers 15.12.2026, noch nicht eingerichtet)

Der Eigentümer will, dass Vyvy AI **auf GitHub und auf Forgejo** gesichert ist und dass die Gewichte **nicht auf dem Mac** liegen. Das Forgejo im Heimnetz (ZimaBlade) ist von außen nicht erreichbar, und ein Läufer in der Cloud kommt nicht hinein; Gewichte können deshalb nur dorthin gelangen, indem das Heimnetz sie selbst holt. Diese Anleitung beschreibt beides. Nichts davon ist eingerichtet, keine Sitzung hat dort etwas angelegt, und das vorhandene Forgejo der Produktwerkzeuge wird nicht mitbenutzt.

## 1. Quelltext (klein, jederzeit)

Einmalig, vom Eigentümer, weil er sich anmeldet (die Sitzung kennt und speichert keine Zugangsdaten):

1. Im Forgejo einen eigenen Benutzer oder eine Organisation für Vyvy anlegen und darin zwei **leere, private** Repositories: `vyvy-ai` und `vyvy-archive`.
2. Im Terminal: `git -C ~/vyvy-ai remote add forgejo http://192.168.0.2:3030/<konto>/vyvy-ai.git` und `git -C ~/vyvy-ai push forgejo main`. Die Anmeldung hinterlegt der Schlüsselbund; danach schiebt die Sitzung nur noch Quelltext nach Forgejo (der Wächter prüft vorher auf Begriffe der Partneranwendung).

## 2. Gewichte (groß, nur vom Heimnetz geholt)

Das Heimnetz (ZimaBlade oder ein anderer Rechner dort, **nicht** dieser Mac) lädt die Release-Anhänge aus dem privaten GitHub-Archiv und legt sie als Release im Forgejo ab:

```bash
# auf dem Heimnetz-Rechner; GITHUB_TOKEN: fine-grained, nur theosmi33-droid/vyvy-archive, Contents: Lesen
# FORGEJO_TOKEN: Zugriff nur auf <konto>/vyvy-archive (Schreiben auf Releases)
TAG=archiv-2026-12-14
mkdir -p ~/vyvy-archiv && cd ~/vyvy-archiv
gh release download "$TAG" --repo theosmi33-droid/vyvy-archive      # braucht GH_TOKEN=$GITHUB_TOKEN
sha256sum -c SHA256SUMS.txt                                          # Teile gegen die Prüfsummen
REL=$(curl -s -X POST -H "Authorization: token $FORGEJO_TOKEN" -H 'Content-Type: application/json' \
  -d "{\"tag_name\":\"$TAG\",\"name\":\"Privates Archiv $TAG\"}" http://192.168.0.2:3030/api/v1/repos/<konto>/vyvy-archive/releases | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])')
for f in *; do curl -s -X POST -H "Authorization: token $FORGEJO_TOKEN" -F "attachment=@$f" \
  "http://192.168.0.2:3030/api/v1/repos/<konto>/vyvy-archive/releases/$REL/assets?name=$f" > /dev/null; done
```

Danach den Zusammenbau und die Prüfung wie im Wiederherstellungsjob von `archive-to-private.yml` (Teile zusammenfügen, SHA-256 gegen `core/operating_profiles.json`). Beide Tokens sind kurzlebig und werden danach widerrufen. Unabhängig davon bleibt ein Forgejo-Release ohne zweite Prüfung keine Sicherung: erst der erneute Abruf mit gleicher Prüfsumme zählt.

## Offene Voraussetzungen beim Eigentümer

Konto und Repositories im Forgejo, die einmalige Anmeldung beim ersten Push, die beiden Tokens für das Holen der Gewichte; und die Entscheidung, auf welchem Rechner im Heimnetz das Holen läuft (Platz für rund 13 GB).
