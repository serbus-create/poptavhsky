# poptavhsky.

Hlídač poptávek a nabídek pro **vhs.** (firma) a **OSVČ remote**. Každý den projde
Jobs.cz, Prace.cz, Freelancer.cz, Webtrh.cz, Shoptet.cz, Profesia.sk, freelancermap.de a dasauge.de, vyfiltruje to, co sedí
na foto / video / grafiku / marketing, a ukáže to ve webovém rozhraní ve stylu vhs.

## Rychlý start (na počítači)
```
pip install -r requirements.txt
python poptavhsky.py
```
Pak otevři `docs/index.html` v prohlížeči (dvojklik).

## Automaticky každý den (zdarma, GitHub)
1. Vytvoř nový repozitář na GitHubu a nahraj do něj celý obsah této složky.
2. Settings → Pages → Source: *Deploy from a branch*, větev `main`, složka `/docs`.
   (Pages u soukromých repozitářů vyžadují placený plán GitHubu. Na free plánu použij
   veřejný repozitář. V datech nejsou citlivé údaje, jen veřejné inzeráty.)
3. Settings → Actions → General → Workflow permissions: *Read and write*.
4. Karta Actions → „Poptavhsky denní běh" → *Run workflow* (první ruční spuštění).

Stránka pak bude na `https://<tvoje-jmeno>.github.io/<repozitar>/` a data se obnoví každé ráno.

## E-mailové upozornění (volitelné)
Po každém běhu přijde e-mail s novými položkami. V repozitáři: Settings → Secrets and
variables → Actions → *New repository secret*, vytvoř:
`SMTP_HOST`, `SMTP_PORT` (465), `SMTP_USER`, `SMTP_PASS`, `MAIL_TO`.
U Gmailu: `smtp.gmail.com`, port 465, heslo = „heslo aplikace“ (Účet Google → Zabezpečení →
Ověření ve 2 krocích → Hesla aplikací). Bez secrets se e-mail prostě neposílá.

## Ladění hledání
Vše je v `config.json`:
- `job_queries` – co se hledá na Jobs.cz / Prace.cz
- `freelancer_categories` – kategorie na Freelancer.cz
- `webtrh_cz` – kategorie poptávek na Webtrh.cz
- `profesia_sk` – `true` zapne Profesia.sk (hledá podle `job_queries`)
- `shoptet_cz` – `true` zapne poptávky z partneri.shoptet.cz
- `include` / `exclude` – slova, která položku vybírají / vyřazují
- profily: „VHS (firma)", „Německo/Rakousko", „OSVČ remote" (můžeš přidat další)

## Poznámky
- Stavy „Zajímá mě / Vyřízeno / Skrýt" se ukládají jen v prohlížeči, kde je klikneš.
- Skript se k webům chová slušně (pauza mezi dotazy, jen veřejné stránky bez přihlášení).
  Shoptet Partneři a Facebook se záměrně neprocházejí (robots.txt / podmínky).
- Když web změní vzhled, daný zdroj může přestat fungovat. Ostatní to nerozbije.
