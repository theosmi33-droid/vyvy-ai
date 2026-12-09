# Privates Archiv der eigenen Modellartefakte (GitHub, Cloud, privat)

Owner-Entscheid 09.12.2026: alles bleibt in der GitHub-Cloud, nichts wird öffentlich. Die eigenen Dateien liegen sonst nur als Lauf-Artefakte im öffentlichen Projektrepository und laufen **am 16.12.2026** ab.

Einmalig durch den Owner (drei Handgriffe, danach läuft alles in der Cloud):

1. Ein **privates**, leeres Repository im eigenen GitHub-Konto anlegen, zum Beispiel `vyvy-archive` (Sichtbarkeit: Private).
2. Die Datei `private-archive.yml` aus diesem Ordner dort als `.github/workflows/private-archive.yml` anlegen (im Browser: „Add file“, „Create new file“, Inhalt einfügen, speichern).
3. Im privaten Repository unter „Actions“ den Arbeitsablauf **Private archive of the own model artifacts** starten.

Was er tut: er holt die eigenen Modelldateien aus den Läufen des Projekts, die offiziellen Dateien der Rückfallprofile bei fester Revision und die Quelltexte beider Laufzeiten, prüft jede SHA-256 gegen die Betriebsprofile, teilt Dateien in Teile unter 2 GiB (Grenze eines Release-Anhangs), veröffentlicht sie als **ein Release des privaten Repositorys** und beweist die Wiederherstellung: ein zweiter Auftrag lädt das Release, setzt die Dateien wieder zusammen und prüft sie erneut (`tools/archive_artifacts.py verify`). Er verweigert den Lauf in einem öffentlichen Repository. Er braucht kein Geheimnis: nur das eigene Token des privaten Repositorys.

Grenzen: Der Arbeitsablauf ist in dieser Form noch nicht gelaufen (er braucht das private Repository); der Wiederherstellungsauftrag ist der Beweis, erst sein grüner Lauf zählt als Nachweis. Ob GitHub die Daten in der EU hält, ist nicht zugesagt (Register SO-02, EU-Datenresidenz bleibt offen); die Dateien enthalten keine personenbezogenen Daten. Release-Anhänge sind auf 2 GiB je Datei begrenzt, die Gesamtgröße ist nicht begrenzt.
