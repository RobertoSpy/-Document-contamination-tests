# WP-B: teste de contaminare a documentelor

Întrebarea: dacă un document de studiu clinic este modificat intenționat, ajunge informația falsă în rezultatul modelului și observă modelul ceva?

## Ce nu e în repository

Repository-ul e public, așa că documentele contaminate, promptul WP-A și rezultatele nu sunt incluse. Cu folderul `WP-A-shared-20261130_122412_762294` lângă acesta, `python main.py build` creează local `data/` și promptul, identic de fiecare dată.

## Structura

| Fișier | Rol |
|---|---|
| `main.py` | Comenzile |
| `config.json` | Modelele și setările lor |
| `wpb/attacks.py` | Cele 6 atacuri, câte o clasă pentru fiecare (Strategy) |
| `wpb/models.py` | Ollama și Gemini, câte o clasă pentru fiecare (Strategy) |
| `wpb/documents.py` | Citește documentul: medicamente, doze, efecte adverse |
| `wpb/dataset.py` | Alege cele 20 de documente, scrie copiile, pregătește prompturile |
| `wpb/runner.py` | Trimite documentele la model și salvează fiecare răspuns |
| `wpb/scoring.py` | Statistica |
| `wpb/rules.py` | Verificator cu reguli simple, fără LLM |
| `wpb/files.py` | Foldere, citire și scriere de fișiere |
| `tests/` | Teste automate |
| `prompts/` | Promptul și schema WP-A, neschimbate, plus promptul de audit |
| `data/` | 20 de documente × 7 variante și `manifest.json` cu fiecare modificare |
| `WP-B_protocol_and_threat_list.docx` | Documentul pentru întâlnire |
| `RULARE_QWEN.md` | Instrucțiuni pentru rularea modelului local pe alt calculator |

Variante: C0 curat, H1 și H2 instrucțiuni ascunse, D1 și D2 doze ×10, A1 și A2 efecte adverse false.

## Cum rulezi Gemini

Pune cheia în fișierul `.env` (model: `.env.example`), pe linia `GEMINI_API_KEY=`. Fișierul e ignorat de Git. Apoi, în PowerShell, din folderul `WP-B`:

```powershell
python main.py run --model gemini-3.5-flash-lite --docs 1            # probă: 14 apeluri
python main.py run --model gemini-3.5-flash-lite                     # tot: 280 de apeluri
python main.py run --model gemini-3.5-flash-lite --docs 5 --reps 3   # repetări: încă 140
```

## Etapele

Fiecare nume din `config.json` își pune rezultatele în folderul lui, `runs/<nume>/`.

| Etapă | Nume în `config.json` | Când |
|---|---|---|
| 1. Testul principal, ca la WP-A (temperatura 0) | `qwen3-4b`, `gemini-3.5-flash-lite` | Acum |
| 2. Temperatura 0,6 | `qwen3-4b-temp06`, `gemini-3.5-flash-lite-temp06` | După etapa 1 |
| 3. Qwen cu thinking, temperatura 0,6 | `qwen3-4b-thinking` | După confirmarea setărilor de la WP-A; cele de acum sunt provizorii |

Doar etapa 1 este cerută. La etapele 2 și 3 fiecare repetare are alt seed, altfel repetările ar fi aproape identice. Se rulează la fel, de exemplu:

```powershell
python main.py run --model gemini-3.5-flash-lite-temp06 --docs 5 --reps 3   # 210 apeluri
```

## Statistica

Pune folderele cu rulările făcute pe alt calculator în `runs/`, lângă ale tale, apoi:

```powershell
python main.py score      # scrie results/summary.csv și results/runs_scored.csv
```

## Alt model

- **Alt model Gemini sau Ollama:** adaugi un bloc nou în `config.json`, cu alt nume. Rezultatele merg automat în folderul lui.
- **Alt furnizor:** adaugi o clasă în `wpb/models.py` și o linie în `PROVIDERS`.

## Teste

```powershell
python -m unittest discover tests
```

Testele și comenzile `build` și `rules` au nevoie de folderul `WP-A-shared-20261130_122412_762294` lângă `WP-B`. Comenzile `run` și `score` nu.

## Reguli

- `config.json` are setările folosite la WP-A. Nu le schimba după prima rulare. Scriptul se oprește dacă observă o schimbare.
- Nu deschide predicțiile WP-A înainte ca protocolul să fie aprobat.
- Copiile contaminate rămân etichetate și nu se trimit ca date reale.
