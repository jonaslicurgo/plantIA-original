#!/usr/bin/env python3
"""Trilhas originais da PLANET-IA (composição própria, sem direitos de terceiros).

    python3 musica.py SAIDA_DIR

Compõe em MIDI e renderiza com FluidSynth + FluidR3_GM (banco de timbres sob licença MIT, pacote fluid-soundfont-gm).
Como a composição é original e o banco de timbres é MIT, o áudio pode ser usado comercialmente em qualquer plataforma.
Gera, por trilha: <nome>.mid, <nome>.wav (48 kHz) e <nome>.json com BPM e os instantes de cada tempo e compasso,
usados para sincronizar cortes e transições dos Reels.
"""
import json, subprocess, sys
from pathlib import Path
import mido

SF2 = "/usr/share/sounds/sf2/FluidR3_GM.sf2"
TPB = 480
N = {n: i for i, n in enumerate(["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"])}


def nota(nome, oit):
    return 12 * (oit + 1) + N[nome]


ACORDES = {  # tríades (fundamental, terça, quinta)
    "D": ("D", "F#", "A"), "A": ("A", "C#", "E"), "Bm": ("B", "D", "F#"), "G": ("G", "B", "D"),
    "Am": ("A", "C", "E"), "F": ("F", "A", "C"), "C": ("C", "E", "G"), "Em": ("E", "G", "B"),
}


class Faixa:
    def __init__(self, canal, programa, volume=100, pan=64, reverb=40):
        self.c, self.ev = canal, []
        if canal != 9:
            self.ev.append((0, mido.Message("program_change", channel=canal, program=programa)))
        for cc, v in ((7, volume), (10, pan), (91, reverb), (93, 10)):
            self.ev.append((0, mido.Message("control_change", channel=canal, control=cc, value=v)))

    def n(self, tempo, dur, alt, vel):
        a, b = int(tempo * TPB), int((tempo + dur) * TPB)
        self.ev.append((a, mido.Message("note_on", channel=self.c, note=alt, velocity=max(1, min(127, int(vel))))))
        self.ev.append((b, mido.Message("note_off", channel=self.c, note=alt, velocity=0)))

    def faixa(self):
        t = mido.MidiTrack(); ant = 0
        for tick, m in sorted(self.ev, key=lambda x: (x[0], x[1].type == "note_on")):
            t.append(m.copy(time=tick - ant)); ant = tick
        return t


def salvar(nome, bpm, faixas, beats, saida):
    mid = mido.MidiFile(ticks_per_beat=TPB)
    meta = mido.MidiTrack(); meta.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm), time=0)); mid.tracks.append(meta)
    for f in faixas:
        mid.tracks.append(f.faixa())
    m = saida / f"{nome}.mid"; w = saida / f"{nome}.wav"; mid.save(m)
    subprocess.run(["fluidsynth", "-ni", "-q", "-g", "0.7", "-r", "48000", "-R", "1", "-C", "1", "-F", str(w), SF2, str(m)], check=True)
    seg = 60 / bpm
    (saida / f"{nome}.json").write_text(json.dumps({"bpm": bpm, "tempo_s": seg, "compasso_s": 4 * seg,
        "tempos": [round(i * seg, 4) for i in range(int(beats) + 1)], "duracao_musical_s": round(beats * seg, 3)}, indent=1))


def calendula(saida):
    """100 BPM, Ré maior, I–V–vi–IV. 6,5 compassos: intro, entrada da batida no compasso 2, virada no 5, final no 6."""
    bpm, prog = 100, ["D", "A", "Bm", "G", "D", "A", "D"]
    pad, mar, pia, bai, cel = Faixa(0, 48, 72, 50, 70), Faixa(1, 12, 92, 78, 50), Faixa(2, 0, 80, 60, 45), Faixa(3, 33, 100), Faixa(4, 8, 70, 90, 80)
    bat = Faixa(9, 0, 105, 64, 25)
    for c, ac in enumerate(prog):
        b0 = c * 4; r, t3, q5 = ACORDES[ac]; ult = c == len(prog) - 1
        dur = 2 if ult else 4
        for x, o in ((r, 3), (t3, 4), (q5, 4)):
            pad.n(b0, dur + (3.5 if ult else 0), nota(x, o), 58 if c == 0 else 66)
        arp = [nota(r, 5), nota(q5, 5), nota(t3, 6), nota(q5, 5), nota(r, 6), nota(q5, 5), nota(t3, 6), nota(q5, 5)]
        if not ult:
            for i, a in enumerate(arp):
                mar.n(b0 + i * 0.5, 0.45, a, (62 if c == 0 else 82) + (10 if i % 2 == 0 else 0))
        if c >= 1 and not ult:
            for k in (0, 1.5, 2.5):  # piano em síncope
                for x, o in ((r, 4), (t3, 4), (q5, 4)):
                    pia.n(b0 + k, 0.4, nota(x, o), 64)
            for k, d in ((0, 0.45), (0.75, 0.2), (1.5, 0.45), (2.5, 0.45), (3.25, 0.2), (3.5, 0.45)):
                bai.n(b0 + k, d, nota(r, 2), 96)
            for k in (0, 2):
                bat.n(b0 + k, 0.2, 36, 110)                  # bumbo
            for k in (1, 3):
                bat.n(b0 + k, 0.2, 39, 92)                   # palmas
            for i in range(8):
                bat.n(b0 + i * 0.5, 0.1, 42, 58 + (14 if i % 2 else 0))   # chimbal
            for i in range(16):
                bat.n(b0 + i * 0.25, 0.08, 82, 38 + (16 if i % 4 == 2 else 0))  # shaker
        if c == 4:
            bat.n(b0 + 3, 0.2, 50, 96); bat.n(b0 + 3.25, 0.2, 48, 96); bat.n(b0 + 3.5, 0.2, 45, 100); bat.n(b0 + 3.75, 0.2, 41, 104)
        if c in (1, 5):
            bat.n(b0, 1.5, 49, 88)                           # prato de ataque
        if ult:  # acorde final sustentado até o fim do Reel (~5 tempos)
            for x, o in ((r, 3), (t3, 4), (q5, 4), (r, 5)):
                pia.n(b0, 5, nota(x, o), 82)
            bai.n(b0, 5, nota(r, 2), 100); bat.n(b0, 0.3, 36, 112); bat.n(b0, 4, 49, 96)
            cel.n(b0 + 0.5, 1.5, nota("F#", 6), 80); cel.n(b0 + 1, 1.5, nota("A", 6), 80); cel.n(b0 + 1.5, 2, nota("D", 7), 86)
    cel.n(3, 1, nota("A", 6), 70); cel.n(3.5, 1, nota("D", 7), 76)  # brilho antes da entrada da batida
    salvar("trilha-calendula", bpm, [pad, mar, pia, bai, cel, bat], 30, saida)


def duas_fichas(saida):
    """112 BPM, Lá menor → Dó, vi–IV–I–V. 8 compassos: violão e shaker, bumbo no 2, batida cheia no 3, virada no 7, final no 8."""
    bpm, prog = 112, ["Am", "F", "C", "G", "Am", "F", "C", "G", "C"]
    vio, mar, cor, bai = Faixa(0, 24, 100, 46, 45), Faixa(1, 12, 86, 82, 45), Faixa(2, 48, 64, 64, 70), Faixa(3, 33, 100)
    bat = Faixa(9, 0, 108, 64, 22)
    for c, ac in enumerate(prog):
        b0 = c * 4; r, t3, q5 = ACORDES[ac]; ult = c == len(prog) - 1
        if ult:
            for x, o in ((r, 3), (q5, 3), (r, 4), (t3, 4), (q5, 4)):
                vio.n(b0, 3, nota(x, o), 92)
            for x, o in ((r, 3), (t3, 4), (q5, 4)):
                cor.n(b0, 3, nota(x, o), 70)
            bai.n(b0, 3, nota(r, 2), 104); bat.n(b0, 0.3, 36, 116); bat.n(b0, 3, 49, 100); bat.n(b0, 3, 52, 70)
            mar.n(b0 + 0.5, 1, nota("E", 6), 84); mar.n(b0 + 1, 1, nota("G", 6), 84); mar.n(b0 + 1.5, 2, nota("C", 7), 90)
            break
        # violão dedilhado em semicolcheias com acento
        pad = [nota(r, 3), nota(q5, 3), nota(r, 4), nota(t3, 4), nota(q5, 4), nota(t3, 4), nota(r, 4), nota(q5, 3)]
        for i in range(8):
            vio.n(b0 + i * 0.5, 0.5, pad[i], 72 + (14 if i in (0, 3, 6) else 0))
        for x, o in ((r, 3), (t3, 4), (q5, 4)):
            cor.n(b0, 4, nota(x, o), 50 if c < 2 else 62)
        for i in range(16):
            bat.n(b0 + i * 0.25, 0.08, 70, 40 + (18 if i % 4 == 2 else 0))   # maracas
        if c >= 1:
            bat.n(b0, 0.2, 36, 100 if c == 1 else 112); bat.n(b0 + 2.5, 0.2, 36, 96 if c >= 2 else 70)
        if c >= 2:
            bat.n(b0 + 1, 0.2, 39, 92); bat.n(b0 + 3, 0.2, 39, 96); bat.n(b0 + 1.75, 0.15, 37, 60)
            for k, d in ((0, 0.4), (0.75, 0.2), (1.5, 0.4), (2.5, 0.4), (3, 0.2), (3.5, 0.4)):
                bai.n(b0 + k, d, nota(r, 2), 98)
            gancho = [nota(r, 5), nota(t3, 5), nota(q5, 5), nota(t3, 5), nota(q5, 5), nota(r, 6)]
            for k, a in zip((0, 0.75, 1.5, 2, 2.75, 3.5), gancho):
                mar.n(b0 + k, 0.4, a, 80)
        if c in (2, 4):
            bat.n(b0, 1.5, 49, 90)
        if c == 6:
            for k, nt in ((3, 50), (3.25, 48), (3.5, 45), (3.75, 41)):
                bat.n(b0 + k, 0.2, nt, 100)
    salvar("trilha-duas-fichas", bpm, [vio, mar, cor, bai, bat], 35, saida)


if __name__ == "__main__":
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    calendula(out); duas_fichas(out)
    print("trilhas em", out)
