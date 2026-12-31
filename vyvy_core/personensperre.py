"""Angaben zu einzelnen Personen außerhalb von Tabellen: Jede Zeile, die erkennbar eine Person nennt und etwas über sie aussagt, wird nicht gezeigt, auch im Fließtext (Eigentümer 28.12.2026).

Die Tabellen-Sperre (tabellensperre.py) sieht Spalten. Hier zählt der Wortlaut, in zwei Schichten, die sich nur ergänzen:
  Bauart   Listen, Formularblöcke, „Name – Wert“ (`_bauart`).
  Satz     Die Zeilen werden zu Sätzen zusammengesetzt. Ein Satz mit einer Person wird ganz gesperrt, mit allen Zeilen, über die er läuft, samt den Folgesätzen mit „Er“/„Sie“ und den Zeilen unter einem Namen
           oder unter einer heiklen Überschrift.
Darüber liegt eine dritte Schicht je Datei (`akte`): Nennt eine Datei eine Person, werden harte Angaben (Gesundheit, Sucht, Glaube, Strafen, Schulden) in jeder ihrer Zeilen gesperrt, und ein Vorgang über eine Person
(Personalakte, Krankmeldung, Abrechnung, Abmahnung, „Betrifft: Name“) wird gar nicht gezeigt.
Erkannt wird eine Person an Anrede, Titel oder Rolle mit Namen, an einem bekannten Vornamen, an einem abgekürzten Vornamen, an einer persönlichen E-Mail-Adresse; zwei großgeschriebene Wörter oder ein einzelnes
unbekanntes Wort zählen nur, wenn der Satz etwas über sie sagt (heikles Wort, „verdient“, „fehlt“, Betrag für sie, „Name – Wert“). Das sperrt auch Harmloses (etwa die Ansprechperson). Es bleibt eine Erkennung, kein Beweis: Ein unbekannter Name ohne Anrede, ohne
bekannten Vornamen und ohne Wert oder heikles Wort geht durch, und Dateinamen werden nicht geprüft.
"""

from __future__ import annotations

import re
import unicodedata

from . import tabellensperre

_VORNAMEN = frozenset(
    """aaron achim adam adelheid adrian agnes ahmed albert alberto aleksandar alex alexander alexandra alexandru alfred ali alice alina aline alois amelie amir ana anastasia andre andrea andreas andrej angela angelika anita anja anke anna annalena anne annette annika anton antonia antonio arne arno arthur astrid axel aylin ayse
barbara bastian beate beatrice beatrix beatriz ben benedikt benjamin bernadette bernd bernhard bettina bianca birgit birgitta björn bogdan boris brigitte britta bruno burak burkhard
carina carla carlo carmen carola carolin caroline carsten cathrin cedric celine cem charlotte chiara chidi chinedu christa christel christian christiane christina christine christof christoph clara claudia claus clemens conny constanze cordula corinna cornelia cristina
dagmar damian daniel daniela dario david davide deborah delia denis deniz dennis detlef diana dieter dietmar dirk dominik dominika dominique doris dorothea dragan
eberhard eckhard eda edith eduard eileen ekaterina elena eleni elfriede elias elif elisa elisabeth elke ella ellen elmar elsa emil emilia emily emine emma emre enrico enzo erhard eric erich erik erika erna ernst erwin esra esther eugen eva evelyn
fabian fabio fabienne fatima fatma felix ferdinand filip finn fiona florian frank franz franziska frauke fred frederik freya friedrich fritz
gabi gabriel gabriele gaby georg gerald gerd gerda gerhard gerlinde gernot gertrud gisela gitta giulia giuseppe goran gottfried gregor greta grit gudrun guido gunnar gunter günter günther gustav
hakan halina hanna hannah hannelore hannes hans harald harry hartmut hasan hedwig heide heidi heike heiko heinrich heinz helen helena helga helmut hendrik henning henrik henry herbert hermann hildegard holger horst hubert hugo hülya
ibrahim ida ignaz karim igor ilka ilona ilse ina ines inga inge ingeborg ingo ingrid irene irina iris irmgard isabel isabella isabelle ivan ivana ivo
jacqueline jakob jan jana jane janin janina janine jannik jannis jasmin jean jelena jennifer jens jeremy jessica jim joachim joan jochen johann johanna johannes john jolanta jonas jonathan jorge josef josephine joshua juan judith julia julian juliane julius jürgen justin jutta
kai kamil kamila karin karina karl karla karlheinz karoline karsten katarina katarzyna katerina katharina kathrin katja katrin kaya kemal kerstin kevin kilian kim kira klara klaus konrad konstantin kornelia kristin kristina krystian krzysztof kurt
lana lara lars laura laurenz lea leah lee lena lenka lennart leo leon leonard leonie leopold levent lias lilian lilli lina linda lino lisa liselotte livia lorenz loretta lothar louis louisa luana luca lucas lucia lucy ludwig luis luisa luise lukas lutz lydia
madeleine magda magdalena maik maike maja malte manfred manuel manuela mara marc marcel marcin marco marcus mareike marek margarete margit margot margret maria mariam marian marianne marie marina mario marion marius mark markus marlene marlies marta martha martin martina marvin mary mateo mathias matteo matthias maurice max maximilian mehmet meike melanie melina melissa merve mia michael michaela michal michelle miguel mihai mike mila milan milena mira miriam mirjam mirko moritz muhammed murat mustafa
nadia nadine nadja natalia natalie natascha nathalie nele nermin nico nicole nicolas niels nikita niklas nikola nikolai nikolaus nils nina nino noah nora norbert
oksana olaf ole oliver olivia olga omar orhan oskar oswald otto
pablo pamela paola pascal patricia patrick patrizia paul paula paulina pavel pawel pedro peer peggy peter petra philip philipp pia pierre piotr
quirin
rafael rainer ralf ralph ramona raphael rebecca regina regine reinhard reinhold renate rene reto ricarda ricardo richard rita robert roberto robin roger roland rolf roman romy ronald ronny rosa rosemarie rosi roswitha rudi rudolf ruth ryan
sabine sabrina sandra sandro sara sarah sascha saskia sebastian selin selina semra sepp serkan sibel sibylle siegfried sieglinde sigrid silke silvia silvio simon simone sina sinan sofia sofie sonja sophia sophie stanislav stefan stefanie steffen stella stephan stephanie steven susan susanne sven svenja svetlana sylvia
tabea tamara tanja tanya tatiana tatjana teresa theo theodor theresa therese thomas thorsten tilo tim timm timo tina tino tobias tom toni torben torsten tristan
udo ueli ulf uli ulla ulrich ulrike urs ursula uta ute uwe
valentin valentina valeria vanessa vera verena veronika victor viktor viktoria vincent viola vittorio vladimir volker
walter waltraud wanda wendelin werner wiebke wilfried wilhelm willi winfried wojciech wolf wolfgang wolfram
xaver xenia
yannick yasemin yasmin yusuf yvonne
zehra zeynep zoe
abdullah ahmet aisha alessandro aleksandra amina amira andrzej arda baran bartosz berat beyza büşra carlos ceren damla dariusz derya dilara dragana ebru efe enes erdem esma feyza francesca furkan giovanni gizem grzegorz hamza hatice hüseyin ilayda ismail javier joanna kadir kerem khaled layla leyla łukasz maciej mahmoud małgorzata melek michał milica miran nenad ömer özge paweł salih samir serhat sevda şeyma snežana tarik tolga tomasz tuğba umut yunus zainab zbigniew zeliha zoran""".split()
)
# Wörter, mit denen eine Zeile beginnt, ohne dass ein Name folgt
_KEIN_ANFANG = frozenset("der die das den dem des ein eine einen einem einer eines kein keine mit ohne für von vom zu zum zur bei im am in an auf aus ab bis seit nach vor über unter um und oder sehr liebe lieber viele beste freundliche herzliche wir sie ich er es ihr ihre ihren unser unsere unsere dieser diese dieses alle jede jeder jedes bitte betreff datum ort neue neuer neues".split())
# Allgemeine Geschäftswörter: als Teil eines „Namens“ ist es keiner
_SACHWORT = re.compile(r"(?i)(?:miete|kosten|preis|betrag|summe|gesamt|netto|brutto|rechnung|angebot|position|artikel|pauschale|gebühr|zuschlag|rabatt|skonto|rate|stunde|satz|anfahrt|material|arbeit|lieferung|menge|stück|zahlung|konto|steuer|frist|termin|zeit|datum|nummer|platz|fläche|raum|verein|amt|verwaltung|firma|bank|versicherung|straße|strasse|gasse|allee|dienst|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|januar|februar|märz|april|mai|juni|juli|august|september|oktober|november|dezember)$|^(?:GmbH|AG|KG|OHG|GbR|eG|Firma|Stadt|Gemeinde|Marktgemeinde|Landkreis|Kreis|Bezirk|Kanton|Magistrat)$")
_KLEIN = r"(?:[a-zß-öø-ÿ’'■\ufffd]|(?![A-Za-zß-öø-ÿ])[^\W\d_])"  # auch „ć“, „ž“ und Zeichen, die die Schrift der Datei nicht hergibt. Die beiden Zweige überschneiden sich nicht, sonst rechnet ein langes Wort exponentiell
_GROSS = rf"(?:[A-ZÀ-ÖØ-ÞĆČĐŁŚŠŻŽ]{_KLEIN}+(?:-[A-ZÀ-ÖØ-ÞĆČĐŁŚŠŻŽ]{_KLEIN}+)*|[A-ZÄÖÜ]{{3,}}(?![a-zäöü]))"
_ANREDE = r"(?:(?:Herrn?|Frau|Fr\.|Hr\.|Dr\.|Prof\.|Mag\.|Dipl\.-Ing\.)\s+)"
_NAME = rf"(?P<anrede>{_ANREDE}+)?(?P<name>{_GROSS},\s+{_GROSS}|(?:[A-ZÄÖÜ]\.\s*)?{_GROSS}(?:\s+(?:von|van|de|zu|der)(?=\s+[A-ZÄÖÜ]))?(?:\s+{_GROSS}){{0,2}})"
_ANFANG = re.compile(rf"^{_NAME}(?P<rest>.*)$")
_ENDE = re.compile(rf"(?P<vor>.*?)(?:\s[-–—=~]{1,3}\s|:\s*|\s*\|\s*|;\s*|,\s*){_NAME}\s*$")
_GELD = re.compile(r"(?:€|EUR|CHF|Fr\.)\s?\d|\d(?:[\d.' ]*\d)?(?:,\d{2}|\.\d{2}|,[-–])?\s?(?:€|EUR\b|CHF\b|Fr\.)|(?<![\d.,])\d{1,3}(?:[.' ]\d{3})*,\d{2}(?![\d.])")
_SENSIBEL_ALT = (r"(?:gehalt|gehält|\blohn|löhne|entlöhnung|bezüge|monatsentgelt|pfändung|pfaendung|diagnos|befund|krank|arbeitsunfähig|attest|behinder|pflegegrad|schwanger|mutterschutz|therapie|psych|burnout|depress|migräne|alkohol|konfession|religion|gewerkschaft|parteimitglied|sexual|geburtsdat|geburtstag|steuer-?id|steueridentifikation|sozialversicher|versichertennummer|\bahv\b|abmahn|kündigungsgrund|vorstraf|vorbestraft|schulden|insolvenz|abgemahn|fehltag|fehlzeit|fehlstunden|elternzeit|karenz|kuraufenthalt|\breha|\barzt|arzt\b|ärzt|klinik|krankenhaus|bandscheibe|infarkt|schlaganfall|kreuzband|rheuma|tinnitus|krebs|tumor|diabetes|epilep|asthma|fraktur|operiert|\bhiv\b|sucht(?:krank|beratung|problem)|prämie (?:für|von)\b|zulage (?:für|von|an)\b|abfindung|sonderzahlung|trennen uns|arbeitsverhältnis[^.]*beenden|gekündigt wird|stundenlohn|monatslohn|freistellung|(?:kündigung|kuendigung) erhalten|zum (?:ende|quartalsende)\b[^.]*\bgehen\b)")
# Harte Angaben: DSGVO Art. 9 und 10, Sucht und private Schulden. Sie zählen als heikles Wort und in einer Datei mit Personen auch ohne Namen in derselben Zeile.
_HART_WOERTER = (r"diagnos|therapie|psych(?!olog)|depress|burnout|angststör|alkohol(?!frei)|drogen|kokain|cannabis|süchtig|suechtig|suchtkrank|suchtproblem|suchtberatung|abhängigkeitserkrank|entzug|schwanger|fehlgeburt|"
                 r"chemo(?!kal|tech)|krebs(?!e)|tumor|\bhiv\b|diabet|epilep|rheuma|tinnitus|infarkt|schlaganfall|bandscheib|kreuzband|fraktur|dialyse|migräne|pfänd|pfaend|privatinsolvenz|privatkonkurs|schulden\b|inhaftier|\bin haft\b|vorstraf|vorbestraft|"
                 r"gestohlen|unterschlag|homosexu|\bschwul|lesbisch|transgender|transsexu|muslim|jüdisch|katholisch|evangelisch|konfession|gewerkschaftsmitglied|\bafd\b|ehescheidung|\bscheidung|\bgdb\b|grad der behinderung|schwerbehind|pflegegrad|"
                 r"krankgeschrieb|arbeitsunf(?:ä|ae)hig|krankenstand|attest(?!ier)|abgemahnt|führerschein|fuehrerschein|allergie|medikament|"
                 r"betreibung|untersuchungshaft|gefängnis|bewährung(?:sstrafe|sauflage|shelfer)|fußfessel|räumungsklage|abschiebung|promille|spielsucht|kaufsucht|magersucht|drogensucht|rückfall|\btrinkt\b|mit (?:einer )?fahne\b|"
                 r"zwillinge|kinderwunsch|\bstillt\b|\bkur\b|rollstuhl|hörgerät|hexenschuss|\bcorona\b|panikattacke|nervenzusammenbruch|suizid|ramadan|kirchenaustritt|fristlos|gefeuert|nicht übernommen|\bpleite\b|"
                 r"rückenproblem|krankschreib|\btrocken seit\b|probezeit nicht|befruchtung|betrunken|alkoholisiert|diebstahl|\bentlassen\b|im (?:\w+ten) monat")
_HART = re.compile(rf"(?i:{_HART_WOERTER})|(?<![\w-])OP\b|-OP\b|\bAU\b|\bhat MS\b")
_SENSIBEL = re.compile(rf"(?i:{_SENSIBEL_ALT}|{_HART_WOERTER})")
_UNSICHTBAR = dict.fromkeys([0x00AD, 0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF])
_IDENTITAET = re.compile(r"(?i)^(?:vor|nach|familien)?name|^(?:mitarbeiter|arbeitnehmer|patient|versicherte|mieter|schüler|bewohner|klient)(?:in|r)?\b|^personal(?:-|\s)?nummer|^geboren|^geburtsdat")
_VERB = re.compile(r"(?i)\b(?:ist|sind|war|waren|wird|werden|wurde|wurden|hat|haben|hatte|hatten|kann|können|muss|müssen|soll|sollen|darf|dürfen|möchte|möchten|bitte|bitten|erhält|erhalten|beträgt|betragen|kommt|kommen|gilt|gelten|findet|finden|liegt|liegen|zahlt|zahlen|steht|stehen|übernimmt|übernehmen|bekommt|bekommen|bleibt|bleiben|gibt|geben|folgt|folgen|teilen|senden|bringen|brauchen|benötigen|prüfen|melden)\b")
_FELD = re.compile(r"^(?P<feld>[A-ZÄÖÜ][^:]{0,40}?)\s*:\s*(?P<wert>\S.*)$")
_VORSATZ = re.compile(r"^(?:\s*(?:[-–—•·*▪►‣]|\d{1,3}[.)])\s+|(?:Kopfzeile|Fußzeile|Fußnote):\s*)+")
_TRENNT = re.compile(r"^\s*(?:(?P<strich>[-–—=~]*[–—][-–—=~]*|[-=~]+(?=\s))|(?P<doppel>:)|(?P<balken>\|)|(?P<strichpunkt>;)|(?P<komma>,))\s*")


def _satz(t: str) -> bool:
    return bool(_VERB.search(t)) or (t.rstrip().endswith((".", "!", "?")) and len(t.split()) >= 8)


def _art_des_namens(m: re.Match) -> str:
    """„stark“ (Anrede oder bekannter Vorname), „schwach“ (zwei großgeschriebene Wörter) oder leer."""
    name = m["name"]
    woerter = [w for w in re.split(r"[\s,]+", name) if w]
    if woerter[0].casefold() in _KEIN_ANFANG:
        return ""
    vorname = woerter[-1] if "," in name else woerter[0]  # „Weber, Anna“
    if m["anrede"] or (len(woerter) >= 2 and vorname.casefold() in _VORNAMEN):
        return "stark"
    if any(_SACHWORT.search(w) for w in woerter):
        return ""
    return "schwach" if len([w for w in woerter if len(w) > 2]) >= 2 else ""


def _eintrag(t: str) -> tuple[bool, str]:
    """(diese Zeile allein sperren, Trennzeichen, wenn sie wie ein Listeneintrag „Person – Wert“ aussieht)."""
    m = _ANFANG.match(t)
    if m and (art := _art_des_namens(m)):
        rest = m["rest"]
        trenner = _TRENNT.match(rest)
        wert = rest[trenner.end():].strip() if trenner else rest.strip()
        direkt = not trenner and bool(_GELD.match(wert)) and len(wert.split()) <= 4  # „Anna Weber 3.217,00 €“
        if wert and (trenner or direkt):
            heikel = bool(_GELD.search(wert) or _SENSIBEL.search(wert))
            zeichen = trenner.lastgroup if trenner else "leer"
            if heikel or (art == "stark" and zeichen in ("strich", "doppel", "balken", "strichpunkt")) or (art == "schwach" and zeichen in ("strich", "balken", "strichpunkt") and len(wert.split()) <= 3):
                return True, zeichen
            return False, zeichen if zeichen != "komma" else ""
    e = _ENDE.match(t)  # „3.217,00 € – Anna Weber“
    if e and _art_des_namens(e) and (_GELD.search(e["vor"]) or _SENSIBEL.search(e["vor"])):
        return True, ""
    return False, ""


def _nennt_person(t: str) -> bool:
    """Irgendwo in der Zeile: eine Anrede oder ein bekannter Vorname, dahinter ein großgeschriebenes Wort."""
    return any(m[1] or m[2].casefold() in _VORNAMEN for m in re.finditer(rf"(?=({_ANREDE})?\b({_GROSS})\s+{_GROSS})", t))


# ---------------------------------------------------------------- Satz: die Person im Fließtext
_ROLLE = (r"(?:Herrn?|Frau|Fr\.|Hr\.|Familie|Fam\.|Dr\.|Prof\.|Mag\.|Ing\.|Dipl\.-Ing\.|Kolleg(?:e|in|en)|Mitarbeiter(?:in)?|Arbeitnehmer(?:in)?|Praktikant(?:in)?|Lernende[rn]?|Patient(?:in)?|Versicherte[rn]?|"
          r"Mr\.|Mrs\.|Ms\.|Mieter(?:in)?|Vermieter(?:in)?|Schüler(?:in)?|Bewohner(?:in)?|Klient(?:in)?)")
_WORT = re.compile(r"[A-ZÀ-ÖØ-ÞĆČĐŁŚŠŻŽ][^\W\d_]*(?:[-’'][^\W\d_]+)*")
_MEHRDEUTIG = frozenset("mark ernst wolf roman frank kai rose art".split())  # Vornamen, die auch gewöhnliche Wörter sind: nur mit einem großgeschriebenen Wort dahinter
_ZUSAMMEN = re.compile(r"([A-ZÄÖÜ][a-zäöüß]+)(?:[A-ZÄÖÜ][a-zäöüß]+)+")
_HAUPTWORT = re.compile(r"(?:ung|heit|keit|schaft|tion|sion|tät|ment|nis|tum|ismus)(?:en|s|se)?$")  # so enden Sachwörter, kaum Nachnamen
_ORT = re.compile(r"(?i)(?:straße|strasse|gasse|platz|allee|schule)$")
_BEGLEITER = frozenset("der die das den dem des ein eine einen einem einer eines kein keine bei beim wegen mit ohne für von vom zu zum zur im am in an auf aus nach vor seit über unter um ihr ihre ihrem ihren ihrer sein seine seinem seinen seiner unser unsere unserem unseren unserer jede jeder jedem jeden dieser diese diesem diesen "
                       "zwei drei vier fünf sechs sieben acht neun zehn elf zwölf wenigen mehreren einigen allen alle".split())
_KEIN_NAME = frozenset("eur chf euro ust mwst total iban bic nr tel kw mo di mi do fr sa so".split())
_PERSOENLICH = r"(?:verdient|wohnt|fehlt|fehlte|erhält|bekommt|arbeitet|schuldet|kündigt|beantragt|bezieht|gekündigt|entlassen|verstorben|befördert|versetzt|verwarnt|abwesend|geboren|geb\.|wohnhaft)"
_HILFSVERB = r"(?:ist|war|hat|hatte|wird|wurde|bleibt|kommt|zahlt|soll|muss|kann|darf|möchte)"
_FIRMA = re.compile(r"^[\s,]*(?:GmbH|AG\b|KG\b|OG\b|OHG|GbR|eG\b|mbH|e\.\s?[UVK]\.|PartG|&|Co\.)")
_DATUM = re.compile(r"(?<![\d.])\d{1,2}\.\s?\d{1,2}\.(?:\s?\d{2,4})?")
_POST = re.compile(r"(?i)\b[\w+-]*[a-zäöü]+[._][a-zäöü]{2,}[\w.+-]*@[\w-]+\.\w")
_DAHINTER = re.compile(r"^\s*(?:[-–—=:|;/→…~]|\.{2,}|,| {2,}|\t)\s*\S")
_FUERWORT = re.compile(r"^(?:Er|Sie|Ihre?[mnrs]?|Seine?[mnrs]?|Deren|Dessen)\b")
_DRITTE = re.compile(r"^(?:(?:Er|Sie)\s+(?:ist|war|hat|hatte|wird|wurde|fehlt|fehlte|verdient|wohnt|bleibt|fällt|leidet|will|möchte|kündigt|gibt|sagt|gab)\b|(?:Sein|Ihr)e?[mnrs]?\s)")  # von jemandem die Rede, nicht die Anrede „Sie können …“
_NACH_ADJEKTIV = re.compile(r"(?<![^\W\d_])(?!(?:haben?|hatten?|wurden?|werden?|könn(?:en|te|ten)|konnten?|müssen|mussten?|sollen|sollten?|wollen|wollten?|dürfen|durften?)\b)[a-zäöüß]{3,}(?:e|en|er|es|em)\s+$")  # kleines Wort mit Adjektivendung davor: ein Hauptwort, kein Name
_BERUFSWORT = frozenset("azubi auszubildende lehrling monteur fahrer geselle meister buchhalterin buchhalter sekretärin praktikantin aushilfe".split())
_FELDVORSATZ = re.compile(r"^[A-ZÄÖÜ][^\W\d_]{2,24}:\s+")
_ABKUERZUNG = frozenset("nr fr hr dr prof z b u a i d h e v bzw ca inkl zzgl abs art str st dipl ing mag fam ggf evtl max min tel ziff lit".split())
_HAENGT = _BEGLEITER | frozenset("und oder sowie ist hat wird wurde erhält bekommt verdient fehlt herr herrn frau".split())  # so endet kein Satz
_GRUSSZEILE = re.compile(r"^(?:Sehr geehrte|Liebe|Guten (?:Tag|Morgen)|Hallo|Hi\b|Hey\b|Grüezi|Servus)\b.*,$")  # steht für sich: sonst hinge der erste Satz des Briefs an der Anrede
_BETRAG_IN_WORTEN = re.compile(r"\d\s?(?:Euro|Franken)\b")
_NACHSATZ = re.compile(r"(?i)\b(?:verdient|wohnt|wohnhaft|fehlte?|abwesend|entlassen|verwarnt|versetzt|befördert|verstorben|geboren|kündige[nt]?)\b")  # in einem Folgesatz reicht das allein
_SCHLUSS = re.compile(r"^(?:Mit freundlich|Freundliche Gr|Viele Gr|Beste Gr|Liebe Gr|Herzliche Gr|Gr(?:uß|uss|üße)\b|LG\b|MfG\b)")
_SATZENDE = re.compile(r"[.!?][\"“”»)]*\s+(?=[A-ZÄÖÜ§„\"«(])")


# Bindewörter, Vorwörter und Umstandswörter: am Satzanfang groß, aber kein Name („Als Zahlungsreferenz ist …“). Nur dort ausgenommen, denn „Morgen“ oder „Dann“ können Nachnamen sein.
_SATZWORT = frozenset(("als wenn weil dass ob wer was wie wo wann welche welcher welches während gegen durch statt trotz binnen innerhalb außerhalb gemäß laut sofern falls damit sobald bevor nachdem obwohl sonst dann daher deshalb dafür darauf davon dazu "
                       "hier dort heute morgen gestern leider bereits noch auch nur mehr pro je zwischen hinter neben somit zudem außerdem ferner jedoch aber denn folgende sämtliche etwaige vorher nachher später spätestens frühestens "
                       "mindestens höchstens sowie sowohl weder beim ins ans ohne bis erst schon unter jede jedes").split())


def _moeglicher_name(w: str) -> bool:
    return len(w) >= 3 and w.casefold() not in _KEIN_ANFANG and not _SACHWORT.search(w) and not _HAUPTWORT.search(w.casefold()) and not _SENSIBEL.search(w) and not _ORT.search(w)


_ANGEREDET = re.compile(rf"\b(?:Herrn?|Frau|Hr\.|Fr\.|Kolleg(?:e|in|en))\s+(?:von\s+)?(?:[A-ZÄÖÜ]\.|(?=({_WORT.pattern})))")  # danach ist jedes große Wort ein Name: „Frau Mai“, „Kollege Jung“, „Herr M.“
_RECHTSFORM = re.compile(rf"(?:[- ]{_WORT.pattern}){{0,2}}\s+(?:GmbH|AG\b|KG\b|OG\b|mbH|e\.\s?[UVK]\.)")


def _starke_person(t: str) -> bool:
    for m in _ANGEREDET.finditer(t):
        if m[1] is None or m[1].casefold() not in _KEIN_ANFANG and not re.match(r"(?i)\d|GmbH", m[1]):
            return True
    for m in re.finditer(rf"\b{_ROLLE}\s*(?::\s*|\s+)(?:{_ROLLE}\s+)*(?=({_WORT.pattern}))", t):
        if (_moeglicher_name(m[1]) or m[1].casefold() in _VORNAMEN) and not _RECHTSFORM.match(t, m.end() + len(m[1])):  # „Mieter: Lindner Consulting GmbH“
            return True
    for m in _WORT.finditer(t):
        w = m[0]
        if _ZUSAMMEN.fullmatch(w) and _ZUSAMMEN.fullmatch(w)[1].casefold() in _VORNAMEN:  # „AnnaWeber“ aus der Texterkennung
            return True
        teile = w.split("-")
        if teile[0].casefold() in _VORNAMEN and not _ORT.search(w) and not re.search(r"(?:\bSankt|\bSt\.)[\s-]*$", t[:m.start()]) and t[m.end():m.end() + 1] != "." and not _RECHTSFORM.match(t, m.end()):  # „Max. 10“, „Peter Huber GmbH“
            if teile[0].casefold() not in _MEHRDEUTIG or re.match(r"\s+[A-ZÄÖÜ][a-zäöüß]{2,}", t[m.end():]):
                return True
    for m in re.finditer(rf"(?<![\w.])[A-ZÄÖÜ]\.\s?({_WORT.pattern})", t):  # „A. Weber“
        if _moeglicher_name(m[1]):
            return True
    for m in re.finditer(rf"({_WORT.pattern}),?\s+[A-ZÄÖÜ]\.(?=\s*(?:[:;,|=(–—-]|\d|$))", t):  # „Weber A.: 3.200“
        if _moeglicher_name(m[1]):
            return True
    return bool(_POST.search(t))


def _namensfunde(t: str) -> list[tuple[str, int, int, str]]:
    """(Wort, Anfang, Ende, Wort davor) für alles, was ein unbekannter Name sein kann: groß geschrieben, kein Sachwort, ohne Begleiter davor."""
    aus = []
    for m in _WORT.finditer(t):
        davor = re.search(r"([^\W\d_]+)\W*$", t[:m.start()])
        if m.start() == 0 and m[0].casefold() in _SATZWORT:
            continue
        if _moeglicher_name(m[0]) and not (davor and davor[1].casefold() in _BEGLEITER - {"für", "an", "von", "bei", "mit"}):  # vor diesen steht auch ein Name ohne Artikel
            aus.append((m[0], m.start(), m.end(), davor[1] if davor else ""))
    return aus


_HART_MIT_WEM = re.compile(rf"^(?:{_WORT.pattern})\s+(?:hat|hatte|ist|war|leidet|fehlt|sitzt|erwartet|kämpft|trinkt|stillt|kommt|kam|wird|soll|fällt|bleibt|nimmt|raucht|bekommt|muss|kann)\b|^{_WORT.pattern}s\s+\w*(?i:krank|diagnos|therapie|attest|pfänd)|"
                           r"(?i:\b(?:der|die|dem|den|unser|unsere|unserem|unseren)\s+(?:\w*(?:dame|leiter|leiterin|fahrer|fahrerin|chef|chefin|monteur|monteurin|kollege|kollegin)|ehemann|ehefrau|azubi|lehrling)\b)")


def _steht_wie_ein_name(t: str, a: int, b: int) -> bool:
    """Im Deutschen ist jedes Hauptwort groß. Als Name zählt ein einzelnes unbekanntes Wort nur, wo ein Name steht: vor oder nach einem Trennzeichen, neben „ist/hat/fehlt“, nach „von/für“,
    hinter dem heiklen Wort („Befund Okafor“) oder in einer knappen Notiz."""
    davor, danach = t[:a], t[b:]
    adjektiv = _NACH_ADJEKTIV.search(davor)
    if adjektiv and not _SENSIBEL.search(adjektiv[0]):  # „eingereichte Ansprüche“, aber nicht „die erkrankte Okafor“
        return False
    letztes = re.search(r"([^\W\d_]*)\W*$", davor)[1]
    return (len(t.split()) <= 5 or bool(re.match(r"\s*(?:[:;|=(–—→/]|-\s|\.{2,}|,\s*(?=[A-ZÄÖÜ\d]))", danach)) or davor.rstrip().endswith((":", "|", "–", "—", "=", ";"))
            or bool(re.match(rf"\s+(?:{_HILFSVERB}|{_PERSOENLICH}|seit|wegen|beim|leidet|fällt)(?!\w)", danach)) or bool(re.search(rf"(?<!\w)(?:{_HILFSVERB}|{_PERSOENLICH}|[Vv]on|[Ff]ür|[Mm]it|dass|weil|wenn|ob)\s+$", davor))
            or bool(_SENSIBEL.search(letztes) or _HART.search(letztes)) or letztes.casefold() in _BERUFSWORT)


def _satz_mit_person(t: str) -> bool:
    """Nennt der Satz eine Person und sagt er etwas über sie aus?"""
    verklebt = re.search(r"[a-zäöüß]_[A-ZÄÖÜ]", t) or any(_ZUSAMMEN.fullmatch(w) and _moeglicher_name(w) and w.casefold() not in _KEIN_NAME for w in _WORT.findall(t))  # „Anna_Weber“, „AnnaWeber“; nicht „MwSt“
    if verklebt and _GELD.search(t):
        return True
    t = t.replace("_", " ")
    if _starke_person(t):
        return True
    if _HART.search(t) and (_HART_MIT_WEM.search(_FELDVORSATZ.sub("", t)) or re.search(r"(?i)\b(?:herrn?|frau)\s+\w{3,}", t)):  # „Hartung hat …“, „MK ist …“, „Grubers …“, „unser Lagerleiter …“, „frau okafor …“
        return True
    funde = [f for f in _namensfunde(t) if f[0].casefold() not in _KEIN_NAME]
    if not funde:
        return False
    if (_SENSIBEL.search(t) or _HART.search(t)) and any(_steht_wie_ein_name(t, a, b) for _, a, b, _ in funde):  # auch ein einzelner unbekannter Name
        return True
    for wort, a, b, _ in funde:  # „Okafor fehlt“, „Seit März wohnt Okafor“, „Okafor wurde … entlassen“
        if re.match(rf"\s+{_PERSOENLICH}(?!\w)", t[b:]) or re.search(rf"(?<!\w){_PERSOENLICH}\s+$", t[:a]) or (a == 0 and re.match(rf"\s+{_HILFSVERB}\b.*?\b{_PERSOENLICH}(?!\w)", t[b:])):
            return True
    for erst, zweit in zip(funde, funde[1:]):  # zwei unbekannte Wörter nebeneinander: Vor- und Nachname
        if not re.fullmatch(r",?\s+", t[erst[2]:zweit[1]]) or _FIRMA.match(t[zweit[2]:]):
            continue
        davor, danach = t[:erst[1]], t[zweit[2]:]
        if _SENSIBEL.search(t) and not _NACH_ADJEKTIV.search(davor):
            return True
        if re.match(rf"\s+(?:{_PERSOENLICH}|{_HILFSVERB})(?!\w)", danach) or re.search(rf"(?<!\w){_PERSOENLICH}(?!\w)", t) or re.search(rf"(?<!\w){_HILFSVERB}\s+$", davor):  # „Gestern hat Ngozi Adebayo …“
            return True
        if re.search(r"(?i)\b(?:für|an|von|bei|mit)\s+$", davor) and (_GELD.search(t) or _BETRAG_IN_WORTEN.search(t) or _DATUM.search(t)):
            return True
        if re.match(r"\s*(?:[-–—=:|;/→…~([]|\.{2,}|,|\t| {2,})\s*(?:(?:EUR|CHF|€)\s*)?\d", danach):
            return True
    return False


_IM_TITEL = frozenset("für von vom zu zur zum und über im am an in der des bei".split())  # kleine Wörter, die in einer Überschrift vorkommen


def _geht_weiter(davor: str, t: str, laeuft: bool) -> bool:
    """Läuft der Satz der Zeile davor in dieser weiter? Schmale Spalten und Scans brechen nach wenigen Wörtern um, und die nächste Zeile beginnt oft mit einem Hauptwort."""
    letztes = davor.split()[-1]
    if davor.endswith((".", "!", "?", ":")):  # „am 03.11.“ und „wurde A.“ enden noch nicht
        return bool(re.search(r"(?:\d\.|(?<![^\W\d_])[^\W\d_]\.)$", davor)) or letztes[:-1].casefold() in _ABKUERZUNG
    if t[:1].islower() or davor.endswith((",", "-")) or letztes.casefold() in _HAENGT:
        return True
    worte = davor.split()
    kurz = len(worte) <= 6 and not _VERB.search(davor) and not _starke_person(davor) and not _SENSIBEL.search(davor)
    ueberschrift = kurz and worte[0].casefold() not in _KEIN_ANFANG and all(w in _IM_TITEL for w in worte if w[:1].islower())  # „Mietvertrag für Bürogeräte“, nicht „Die Prämie für …“
    if ueberschrift and _VERB.search(t) and not (laeuft and len(worte) <= 2):  # darunter ein Satz mit eigenem Verb; in schmalen Spalten läuft er weiter
        return False
    if kurz and re.search(r"\d", davor) and re.search(r"\d", t) and not any(w.casefold() in _BEGLEITER for w in worte):  # zwei Zeilen einer Aufzählung mit Mengen
        return False
    if _FELD.match(davor) or re.match(r"\d+\s+(?:x\s+)?[A-ZÄÖÜ]", t):  # „Geliefert durch: …“ und „2 Kartons …“ sind eigene Zeilen
        return False
    if _GELD.search(davor) or letztes[-1].isdigit():  # Tabellen- und Listenzeile
        return False
    if len(davor) >= 55 or any(w.islower() for w in davor.split()) or laeuft and len(davor.split()) <= 2:  # mitten im Satz steht „Raghunathan“ allein in der Zeile
        return True
    return t.split()[0].casefold() not in _KEIN_ANFANG and any(w.islower() for w in t.split())  # „Herr Kerem“ / „Yilmaz ab Januar …“, aber nicht Liste / „Die Frist …“


def _saetze(rein: list[str], roh: list[str]) -> list[tuple[str, list[int]]]:
    """Die Zeilen zu Sätzen zusammengesetzt, je Satz mit den Nummern der Zeilen, über die er läuft."""
    absaetze: list[list[int]] = []
    for i, t in enumerate(rein):
        davor = rein[i - 1] if i else ""
        weiter = bool(i and t and davor) and _geht_weiter(davor, t, bool(absaetze) and len(absaetze[-1]) > 1) and not _VORSATZ.match(roh[i]) and not _FELD.match(t) and not _GRUSSZEILE.match(davor) and not _GRUSSZEILE.match(t) and not _SCHLUSS.match(t)
        if weiter:
            absaetze[-1].append(i)
        else:
            absaetze.append([i])
    aus = []
    for absatz in absaetze:
        text, von = "", []
        for i in absatz:
            if text.endswith("-") and rein[i][:1].islower():
                text = text[:-1]  # Silbentrennung
            elif text:
                text += " "
            von.append((len(text), i))
            text += rein[i]
        grenzen = [0]
        for m in _SATZENDE.finditer(text):
            wort = re.search(r"([^\W_]*)$", text[:m.start()])[1]
            if not (wort.casefold() in _ABKUERZUNG or (wort.isdigit() and len(wort) <= 2) or len(wort) == 1):
                grenzen.append(m.end())
        grenzen.append(len(text))
        for a, b in zip(grenzen, grenzen[1:]):
            zeilen_ = [i for k, (start, i) in enumerate(von) if start < b and (von[k + 1][0] if k + 1 < len(von) else len(text) + 1) > a]
            if zeilen_:
                aus.append((text[a:b].strip(), zeilen_))
    return aus


def _satzschicht(rein: list[str], roh: list[str]) -> set[int]:
    aus: set[int] = set()
    davor, vorige = False, ("", [])
    for satz, nummern in _saetze(rein, roh):
        heikel = bool(_SENSIBEL.search(satz) or _NACHSATZ.search(satz))
        ohne_feld = _FELDVORSATZ.sub("", satz)  # „Ergebnis: Sie will …“
        fuerwort = bool(_FUERWORT.match(ohne_feld))
        dritte = bool(_DRITTE.match(ohne_feld))
        davor = _satz_mit_person(satz) or (dritte and heikel) or (davor and (fuerwort or heikel))  # „Sie ist wegen … abwesend“ sagt etwas über jemanden, auch wenn der Name nicht erkannt wurde
        if davor:
            aus.update(nummern)
            if dritte and heikel and _namensfunde(vorige[0]):  # dann steht der Name im Satz davor
                aus.update(vorige[1])
        vorige = (satz, nummern)
    return aus


_NUR_NAME = re.compile(rf"^(?:{_ROLLE}\s+)*(?:[A-ZÄÖÜ]\.\s?)?{_WORT.pattern}(?:,?\s+{_WORT.pattern}){{0,2}}\s*:?$")
_ANGABE = re.compile(rf"(?i)^(?:(?:EUR|CHF|€)\s*)?[\d.,' :/-]+(?:€|EUR|CHF|Std\.?|Tage)?$|\b{_PERSOENLICH}(?!\w)|^(?:adresse|anschrift|wohnort|telefon|mobil|iban|eintritt|austritt|stundensatz|urlaub|resturlaub|abwesen|fehlzeit|fehltage|zulage|prämie|bonus|sv-)")


_TRENNUNG = re.compile(r"(?i)kündig|kuendig|gekündigt|entlass|abgemahnt|abmahn")
_PERSONENFELD = re.compile(r"(?i)^(?:(?:vor|nach|familien)?name|kind|antragsteller(?:in)?|schuldner(?:in)?|patient(?:in)?|versicherte[rn]?|mitarbeiter(?:in)?|absender(?:in)?|mieter(?:in)?|schüler(?:in)?|von)\s*:?\s*$|"
                           r"^(?:kind|antragsteller(?:in)?|schuldner(?:in)?|patient(?:in)?|versicherte[rn]?)\s*:\s*\S")


def _formular(rein: list[str]) -> set[int]:
    """Ein Feld, das nach einer Person fragt („Name“ allein, „Kind: …“): Es und die kurzen Zeilen darunter gehören zu ihr."""
    aus: set[int] = set()
    for i, t in enumerate(rein):
        if not _PERSONENFELD.match(t):
            continue
        block = [i]
        for j in range(i + 1, min(i + 9, len(rein))):
            if not rein[j] or _satz(rein[j]) or len(rein[j].split()) > 6:
                break
            block.append(j)
        if len(block) > 1 or ":" in t:
            aus.update(block)
    return aus


def _darunter(rein: list[str], gesperrt: set[int]) -> set[int]:
    """Was unter einem Namen oder einer heiklen Überschrift („Krankmeldungen“) steht und dazu gehört."""
    aus: set[int] = set()
    for i, t in enumerate(rein):
        if not 0 < len(t.split()) <= 6 or t.endswith((".", "!", "?")) or t.startswith("§"):
            continue
        if (_SENSIBEL.search(t) or t.endswith(":") and _TRENNUNG.search(t)) and not _GELD.search(t):  # Überschrift: die Liste darunter, bis wieder ein ganzer Satz kommt
            for j in range(i + 1, min(i + 60, len(rein))):
                if rein[j].startswith("§") or _satz(rein[j]) or len(rein[j].split()) > 8:
                    break
                aus.add(j)
        if i in gesperrt and _NUR_NAME.match(t):  # Name für sich: die Angaben darunter, mit höchstens einer anderen Zeile dazwischen
            fremd: list[int] = []
            for j in range(i + 1, min(i + 9, len(rein))):
                if _ANGABE.search(rein[j]) or _SENSIBEL.search(rein[j]) or _FUERWORT.match(rein[j]):
                    aus.update([*fremd, j])
                    fremd = []
                elif fremd or not rein[j] or _satz(rein[j]) or _NUR_NAME.match(rein[j]):
                    break
                else:
                    fremd = [j]
    return aus


def _norm(t: str) -> str:
    """Ligaturen, zerlegte Umlaute und unsichtbare Trennzeichen dürfen ein Wort nicht verstecken."""
    return unicodedata.normalize("NFKC", t).translate(_UNSICHTBAR)


# ---------------------------------------------------------------- Datei: was zusammengehört, auch über Zeilen und Seiten
_VORGANG = re.compile(r"(?i)personalakte|personalgespräch|mitarbeitergespräch|arztbrief|ärztliche|\battest\b|arbeitsunfähigkeit|krankmeldung\b|lohnabrechnung|gehaltsabrechnung|lohnzettel|entgeltabrechnung|eingliederungsmanagement|abmahnung(?!en)|verwarnung(?!en)")
_VORGANG_MIT_PERSON = re.compile(r"(?i)kündigung(?!s)|kuendigung(?!s)|pfändung(?!en)|pfaendung(?!en)|zeugnis(?!\s+(?:der|des|die|über))|befund|gesprächsnotiz|aufhebungsvertrag|beurteilung(?!en)|(?-i:\bBEM\b)")
_VORGANG_ALLEIN = re.compile(r"(?i)^(?:\S*(?:vertraulich|persönlich)\S*\s+)?(?:personalakte|arztbrief|ärztliches? attest|attest\b|arbeitsunfähigkeit|krankmeldung\b|lohnabrechnung|gehaltsabrechnung|lohnzettel|entgeltabrechnung)")  # die Überschrift ist die Dokumentart selbst
_PERSONALBRIEF = re.compile(r"(?i)bruttogehalt|monatsgehalt|ihr(?:\s+neues)? gehalt|arbeitsverhältnis|arbeitszeit|probezeit|unentschuldigt|teilzeit")  # zusammen mit einer Anrede an einen Namen: ein Schreiben an eine Person über ihre Anstellung
_ANREDEZEILE = re.compile(rf"^(?:Sehr geehrte[r]?|Liebe[r]?|Hallo|Guten (?:Tag|Morgen))\s+(?:Herrn?|Frau)\s+{_WORT.pattern}")
_ALLGEMEIN = re.compile(r"(?i)\b(?:verboten|untersagt|gesetzlich\w*|dürfen nicht|gelten die|gilt die)\b")  # „Drogen sind verboten“: eine Regel für alle, keine Angabe über jemanden
_NAMENSFELD = re.compile(r"(?i)^(?:teilnehmer(?:innen)?|anwesende?|patient(?:in)?|mitarbeiter(?:in)?|thema|kontoinhaber(?:in)?|betroffene(?: person)?|von|antragsteller(?:in)?|schuldner(?:in)?|versicherte[rn]?|kind|(?:vor|nach|familien)?name|betreff|betrifft)\s*:\s*")
_GRUSSNAME = re.compile(r"^(?:Hi|Hallo|Hey|Liebe[r]?|Grüezi|Servus|Guten (?:Tag|Morgen))\s+([A-ZÄÖÜ][a-zäöüß]{2,})\b")
_SACHFELD = re.compile(r"(?i)^(?:betreff|betrifft|thema)\s*:")  # hier steht meist eine Sache: ein Name nur, wenn der ganze Rest wie einer aussieht
_NUR_FELD = re.compile(r"(?i)^(?:befund|kündigung|pfändung|zeugnis)\s*:\s*\S")  # ein Formularfeld ist kein Titel
_BETREFF_PERSON = re.compile(rf"^(?i:betreff|betrifft|betr\.|re|zu)\s*:?\s+(?:{_ROLLE}\s+)*{_WORT.pattern}(?:,?\s+{_WORT.pattern}){{1,2}}\s*$")


def _titel(t: str) -> bool:
    return 0 < len(t.split()) <= 8 and not t.startswith("§") and not t.endswith((".", "!", "?", ","))


def _nachname(w: str) -> bool:
    return len(w) >= 3 and w[:1].isupper() and _moeglicher_name(w) and w.casefold() not in _KEIN_NAME | _MEHRDEUTIG and not re.match(r"(?i)(?:herr|frau|familie|dr|prof|gmbh|damen|herren|team|büro)", w)


def _namen(rein: list[str]) -> set[str]:
    """Die Namen, die in der Datei vorkommen. Wer einmal genannt ist, ist es in jeder Zeile, auch ohne Anrede („Teilnehmer: …, Szabo“ und später „Szabo hatte …“)."""
    aus: set[str] = set()
    for i, t in enumerate(rein):
        for m in re.finditer(rf"\b(?:Herrn?|Frau|Hr\.|Fr\.|Familie|Kolleg(?:e|in|en)|Dr\.|Mag\.)\s+(?:(?:Dr\.|Mag\.)\s+)?({_WORT.pattern})(?:\s+({_WORT.pattern}))?", t):
            if not _RECHTSFORM.match(t, m.end(1)):
                aus.update(w for w in m.groups() if w and (w.casefold() in _VORNAMEN or _nachname(w)))
        worte = list(_WORT.finditer(t))
        for a, b in zip(worte, worte[1:]):
            if a[0].casefold() in _VORNAMEN - _MEHRDEUTIG and re.fullmatch(r",?\s+", t[a.end():b.start()]) and _nachname(b[0]) and not _RECHTSFORM.match(t, b.end()):
                aus.update((a[0], b[0]))
        aus.update(m[1] for m in re.finditer(rf"(?<![\w.])[A-ZÄÖÜ]\.\s?({_WORT.pattern})", t) if _nachname(m[1]))
        feld = _NAMENSFELD.match(t)
        if feld and not _RECHTSFORM.search(t):
            wert = t[feld.end():]
            if not _SACHFELD.match(t) or _NUR_NAME.match(wert) and all(_nachname(w) or w.casefold() in _VORNAMEN for w in _WORT.findall(wert)):
                aus.update(f[0] for f in _namensfunde(wert) if _nachname(f[0]))
        gruss = _GRUSSNAME.match(t)
        if gruss and _nachname(gruss[1]):
            aus.add(gruss[1])
        if i and _SCHLUSS.match(rein[i - 1]) and 0 < len(t.split()) <= 3:  # die Unterschrift unter dem Gruß
            aus.update(w for w in _WORT.findall(t) if _nachname(w))
    return aus


def _datei(roh: list[str], dateiname: str) -> tuple[list[str], str, set[str], bool, list[str]]:
    """(Zeilen ohne Vorsätze, Dateiname als Satz, Namen, „eine Person kommt vor“, Überschriften samt Dateiname) einer Datei."""
    rein = [_VORSATZ.sub("", _norm(t)).strip() for t in roh]
    name = re.sub(r"[_\-.]+", " ", _norm(dateiname.rsplit(".", 1)[0]))
    namen = _namen(rein)
    person = bool(namen) or bool(zeilen(roh)) or bool(name and _satz_mit_person(name))
    koepfe = [r for r, t in zip(rein, roh) if _titel(r) and t.startswith(("Kopfzeile:", "Fußzeile:"))] + [r for r in rein[:8] if _titel(r)] + [name]
    return rein, name, namen, person, koepfe


def _ganze_datei(rein: list[str], person: bool, koepfe: list[str], personalbrief: re.Pattern) -> bool:
    """Ist die ganze Datei ein Vorgang über eine Person?"""
    ganz = any(_VORGANG_ALLEIN.match(k) for k in koepfe) or person and any(_VORGANG.search(k) for k in koepfe) or person and any(_VORGANG_MIT_PERSON.search(k) and not _NUR_FELD.match(k) for k in koepfe)
    ganz = ganz or any(_BETREFF_PERSON.match(k) and _satz_mit_person(k) for k in rein[:12] + koepfe)
    return bool(ganz or any(_ANREDEZEILE.match(r) for r in rein) and any(personalbrief.search(r) for r in rein))


# ---------------------------------------------------------------- Sicherheitsnetz in freigegebenen Ordnern
# In einem freigegebenen Ordner gilt keine zeilenweise Sperre; nur eine ganze Datei, deren Kopf, Betreff oder Dateiname einen Personalvorgang verrät, wird nicht gelesen. Rechnungen und Angebote trifft das nicht.
_VORGANG_ALLEIN_WEITERE = re.compile(r"(?i)^(?:\S*(?:vertraulich|persönlich)\S*\s+)?(?:gehaltszettel|verdienstabrechnung|verdienstbescheinigung|gehaltsnachweis|lohnkonto|lohnliste|gehaltsliste)")
_BELEGNUMMER = re.compile(r"(?i)^(?:rechnungs|angebots|auftrags|lieferschein|bestell)-?\s?(?:nummer|nr\.?)")
# wie _PERSONALBRIEF, aber „Arbeitszeit“ nur als eigene Arbeitszeit: auf Rechnungen und Angeboten steht das Wort für die Leistung
_PERSONALBRIEF_FREI = re.compile(r"(?i)bruttogehalt|monatsgehalt|ihr(?:\s+neues)? gehalt|arbeitsverhältnis|ihre[rn]?\s+(?:\w+\s+)?arbeitszeit|wochenarbeitszeit|probezeit|unentschuldigt|teilzeit(?:stelle|beschäftigung|arbeit)|in teilzeit")


def _kaufmaennisch(rein: list[str], name: str) -> bool:
    """Weist sich die Datei als Rechnung, Angebot oder anderer Beleg aus: im Dateinamen, in einer Überschrift oder durch Umsatzsteuer oder Rechnungsbetrag?"""
    if tabellensperre._BELEG.search(name):
        return True
    if any(_titel(t) and (tabellensperre._BELEG.match(t) or _BELEGNUMMER.match(t)) for t in rein[:15]):
        return True
    return any(tabellensperre._SUMMENWORT.search(t) and tabellensperre._BETRAEGE.search(t) for t in rein)


def vorgang(roh: list[str], dateiname: str = "") -> bool:
    """Für freigegebene Ordner: Wird die ganze Datei wegen Kopf, Betreff oder Dateiname (oder als Schreiben über eine Anstellung) nicht gelesen? Eine Erkennung, kein Beweis."""
    rein, name, _, person, koepfe = _datei(roh, dateiname)
    # Unter einer Beleg-Überschrift ist „Lohnabrechnungen, 9 Arbeitnehmer …“ eine Position (Rechnung der Steuerberatung), keine Dokumentart; eine Zeile mit Betrag ist nie eine.
    beleg = next((i for i, t in enumerate(rein[:15]) if _titel(t) and (tabellensperre._BELEG.match(t) or _BELEGNUMMER.match(t))), len(rein))
    positionen = set(rein[beleg + 1:])
    if any((_VORGANG_ALLEIN.match(k) or _VORGANG_ALLEIN_WEITERE.match(k)) and k not in positionen and not tabellensperre._BETRAEGE.search(k) for k in koepfe):
        return True
    if _kaufmaennisch(rein, name):
        return False
    return _ganze_datei(rein, person, koepfe, _PERSONALBRIEF_FREI)


def akte(roh: list[str], sichtbar: list[str], dateiname: str = "") -> set[int]:
    """Nummern der sonst sichtbaren Zeilen einer Datei, die wegen dessen nicht gezeigt werden, was anderswo in ihr steht. `roh`: alle gelesenen Zeilen, auch die gesperrten."""
    rein, _, namen, person, koepfe = _datei(roh, dateiname)
    if _ganze_datei(rein, person, koepfe, _PERSONALBRIEF):
        return set(range(len(sichtbar)))
    genannt = re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, sorted(namen)))})s?(?!\w)") if namen else None
    aus = set()
    for i, t in enumerate(map(_norm, sichtbar)):
        if genannt and genannt.search(t) or person and _HART.search(t) and not (_ALLGEMEIN.search(t) and not _FUERWORT.match(t)):
            aus.add(i)
    return aus


_BETRIEB = re.compile(r"\b(?:GmbH|AG|KG|OG|OHG|GbR|eG|mbH|PartG)\b|\be\.\s?[UVK]\.|(?i:kanzlei|gemeinde|büro|verwaltung|genossenschaft|stiftung|verein\b)")
_HEILBERUF = re.compile(r"(?i)praxis|ordination|arzt|ärzt|klinik|therap|apotheke|\blabor|pflege|psych|hospiz|\breha|heim\b|sanitätshaus")


def heikel(t: str) -> bool:
    """Trägt die Zeile ein Wort zu Gehalt, Gesundheit, Glaube, Strafen oder Schulden?"""
    return bool(_SENSIBEL.search(_norm(t)))


def nennt_jemanden(t: str) -> bool:
    """Steht in der Zeile erkennbar eine Person (Anrede, Rolle, Vorname, abgekürzter Name)?"""
    t = _norm(t)
    return _starke_person(t) or _nennt_person(t)


def namenszeile(t: str) -> bool:
    """Eine Zeile, die eine Person nennt und kein Feld „Bezeichnung: Wert“ ist: in einem spaltigen Block der Hinweis auf eine Liste über Menschen."""
    return nennt_jemanden(t) and not _FELD.match(_norm(t).strip())


def sagt_etwas_ueber_jemanden(t: str) -> bool:
    return _satz_mit_person(_norm(t))


def heilberuf(t: str) -> bool:
    return bool(_HEILBERUF.search(_norm(t)))


def ohne_firmen(zeile: str, parteien: tuple[str | None, ...]) -> str:
    """Die Zeile, in der Rechnungsparteien, die erkennbar ein Betrieb sind, durch „Betrieb“ ersetzt sind: nur für die Prüfung, gezeigt wird die Zeile selbst."""
    for p in parteien:
        if p and _BETRIEB.search(p) and not heilberuf(p):
            zeile = zeile.replace(p, "Betrieb")
    return zeile


def dateiname_verraet(name: str) -> bool:
    """Steht im Dateinamen eine Person zusammen mit dem, worum es bei ihr geht („Kuendigung Okafor“)?"""
    n = re.sub(r"[_\-.]+", " ", _norm(name.rsplit(".", 1)[0]))
    worum = re.compile(rf"(?i:{_SENSIBEL.pattern}|{_VORGANG.pattern.replace('(?i)', '')}|kündig|kuendig|fristlos)|\bAU\b|\bBEM\b|{_HART.pattern}")
    if not worum.search(n):
        return False
    return _satz_mit_person(n) or any(_nachname(w) and not worum.search(w) for w in _WORT.findall(n))


def zeilen(texte: list[str]) -> set[int]:
    """Nummern (ab 0) der Zeilen, die Angaben zu einzelnen Personen tragen und nicht gezeigt werden."""
    texte = [_norm(t) for t in texte]
    rein = [_VORSATZ.sub("", t).strip() for t in texte]
    aus = _bauart(rein) | _satzschicht(rein, texte) | _formular(rein)
    aus |= _darunter(rein, aus)
    # Ein umbrochener Wert: der kurze Rest in der nächsten Zeile gehört dazu
    for i in sorted(aus):
        if i + 1 < len(rein) and not rein[i].endswith((".", "!", "?")) and not _satz(rein[i + 1]) and 0 < len(rein[i + 1].split()) <= 3 and rein[i + 1][:1].islower():
            aus.add(i + 1)
    return aus


def _bauart(rein: list[str]) -> set[int]:
    """Listen, einzelne „Name – Wert“-Zeilen und Formularblöcke."""
    saetze = [_satz(t) for t in rein]
    aus: set[int] = set()
    listen: list[str] = []  # je Zeile das Trennzeichen eines Listeneintrags, sonst leer
    for i, t in enumerate(rein):
        if saetze[i]:
            listen.append("")
            continue
        sperren, zeichen = _eintrag(t)
        feld = _FELD.match(t)
        # Ein sensibles Wort zählt als Name eines Feldes („Befund: …“) oder neben einer Person; „Physiotherapie“ in einer Anschrift nicht
        if sperren or (feld and _SENSIBEL.search(feld["feld"])) or (_SENSIBEL.search(t) and _nennt_person(t)):
            aus.add(i)
        listen.append(zeichen)

    def laeufe(gehoert) -> list[list[int]]:
        alle, lauf = [], []
        for i in range(len(rein)):
            if gehoert(i) and (not lauf or gehoert(i, lauf[-1])):
                lauf.append(i)
            else:
                alle.append(lauf)
                lauf = [i] if gehoert(i) else []
        return [x for x in [*alle, lauf] if len(x) >= 2]

    # Mehrere Personen untereinander: auch mit Werten, die kein Wort verrät (eine Diagnose, ein Vermerk)
    for lauf in laeufe(lambda i, davor=None: bool(listen[i]) and (davor is None or listen[davor] == listen[i])):
        aus.update(lauf)

    # Formularblock: „Feld: Wert“ untereinander, sobald ein Feld eine Person benennt oder eines schon gesperrt ist
    felder = [None if saetze[i] else _FELD.match(t) for i, t in enumerate(rein)]
    for lauf in laeufe(lambda i, davor=None: felder[i] is not None and len(felder[i]["feld"].split()) <= 4 and len(felder[i]["wert"].split()) <= 8):
        if any(_IDENTITAET.search(felder[i]["feld"]) or i in aus for i in lauf):
            aus.update(lauf)
    return aus
