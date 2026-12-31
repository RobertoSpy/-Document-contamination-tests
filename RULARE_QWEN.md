# Cum rulezi testele WP-B pe Qwen

Ai nevoie de Python 3.10 sau mai nou și de Ollama pornit, cu `qwen3:4b`, același ca la WP-A. Nu se instalează pachete Python.

1. Dezarhivează folderul.

2. Setările de la WP-A sunt deja în `config.json`, nu trebuie să schimbi nimic. La pornire, scriptul verifică singur:
   - **digestul modelului:** dacă diferă de cel de la WP-A, se oprește.
   - **versiunea de Ollama:** dacă nu e 0.40.17, doar avertizează și o notează. Dacă poți instala ușor 0.40.17, e mai bine; altfel, rulează așa.

3. Deschide un terminal în folderul `WP-B` (cel cu `main.py`) și fă o probă pe un document, adică 14 apeluri:

   ```
   python main.py run --model qwen3-4b --docs 1
   ```

   La fiecare apel trebuie să apară `ok`. Dacă apare `error`, trimite-i lui Roberto mesajul și oprește-te aici.

4. Rulează tot, adică 280 de apeluri. Cele din probă nu se repetă:

   ```
   python main.py run --model qwen3-4b
   ```

   Poți opri oricând cu `Ctrl+C`. Aceeași comandă continuă de unde a rămas.

5. Rulează repetările pentru stabilitate, încă 140 de apeluri:

   ```
   python main.py run --model qwen3-4b --docs 5 --reps 3
   ```

   Aici se termină testul principal. În `config.json` mai sunt `qwen3-4b-temp06` și `qwen3-4b-thinking`, pentru mai târziu. Nu le rula încă.

6. Trimite-i lui Roberto folderul `runs`. Versiunea de Ollama și setările sunt salvate în el.

Nu schimba setările după pasul 3. Dacă trebuie, șterge întâi `runs/qwen3-4b` și ia-o de la capăt.

Documentele din `data` sunt modificate intenționat și etichetate. Nu le folosi ca date reale.
