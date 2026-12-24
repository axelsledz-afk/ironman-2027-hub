#!/usr/bin/env python3
"""
37-Weken Pro-Grade Maatwerk Trainingsplan Generator (21 dec 2026 – 5 sep 2027)
voor Axel Sledz — IRONMAN Belgium Knokke-Heist (5 september 2027).

Geoptimaliseerd op basis van pro-benchmarks (80/20 Endurance, Joe Friel,
MyProCoach, Scientific Triathlon) & moderne ITBS sportgeneeskunde:
- ITBS-veilige loopprogressie: 0% lopen in W1–W11, mini-plyo brug in W10–W11,
  vanaf W12 max +10–14%/week (nul gevaarlijke sprongen!), hoge cadans (176–182 spm)
  + 'spoorrails / geen crossover gait' cue, max duurloop gecapt op 2u20.
- Altijd minstens 2×/week zwemmen (3× in Base/Build/Piek/Taper; enkel vakantie W7 = 0).
- 2×/week Upper Body (Chest & Back + Shoulders & Arms) t/m Peak Week W34 (ook in piekweken!),
  volledig gedropt in de 3-weekse Taper (W35–W37) voor maximale frisheid & zwem/aero-elasticiteit.
- Kine-Benen: 2×/wk in opbouw (glutes, hamstrings extra L, R-quad), 1× licht isometrisch in W35,
  0% zware/excentrische kracht in de laatste 12 dagen voor Race Day!
- Expliciete IM-race-wattage aero-blokken (3×30', 3×40', 2×60', 3×45' @ 70–73% FTP)
  in de lange zomerritten mét volledige Intervals.icu / Garmin Edge workout-syntax!
- 1–2u fiets/zwem ingepland op alle 5 TimeEdit januari-examendagen (en Sem 2 blok).
"""

import csv
import json
import os
import sqlite3
from datetime import date, datetime, timedelta

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("IRONMAN_DB_PATH") or os.path.join(APP_DIR, "data", "ironman.db")
CSV_PATH = os.path.abspath(os.path.join(APP_DIR, "..", "garmin_export_2026", "activities.csv"))

START_MONDAY = date(2026, 12, 21)
RACE_DATE = date(2027, 9, 5)

MILESTONES = {
    "2027-01-05": {"type": "exam", "label": "Examen: Financiële intermediatie (09:00–12:00)"},
    "2027-01-11": {"type": "exam", "label": "PC-examen: Applied econometrics (09:00–11:00)"},
    "2027-01-15": {"type": "exam", "label": "PC-examen: Corporate finance (09:00–11:00)"},
    "2027-01-18": {"type": "exam", "label": "Examen: Machine learning for business (09:00–12:00)"},
    "2027-01-26": {"type": "exam", "label": "Laatste examen: Macroeconomic policy (09:00–11:00)"},
    "2027-01-28": {"type": "milestone", "label": "Bikefit Giant Propel (R-knie & aero check!)"},
    "2027-01-30": {"type": "vacation", "label": "Start vakantie (30 jan – 8 feb)"},
    "2027-02-06": {"type": "milestone", "label": "23e Verjaardag Axel!"},
    "2027-02-09": {"type": "milestone", "label": "Start Semester 2 op kot + 33,33m zwembad"},
    "2027-02-17": {"type": "milestone", "label": "Richtdatum Fiets-Labotest + 4iiii powermeter"},
    "2027-04-03": {"type": "race_opt", "label": "Optioneel: Ronde van Vlaanderen Cyclo (op het gemak)"},
    "2027-05-15": {"type": "exam", "label": "Start Blok Semester 2 (15 mei – 26 jun)"},
    "2027-05-21": {"type": "exam", "label": "Slotevent Integratieproject HI (12:30–18:00)"},
    "2027-06-26": {"type": "milestone", "label": "Einde Examens Semester 2 — Start Zomerpiek!"},
    "2027-09-05": {"type": "race", "label": "RACE DAY: IRONMAN Belgium Knokke-Heist!"},
}

WEEKS_META = [
    # (week_num, phase, phase_color, title, focus, target_hours, r2r_stage, carbs_hr, is_recovery, is_exam, is_vacation)
    (1,  "Fase 0 • Examenblok", "#6366F1", "Kerst & Blok Start", "Knie kalmeren (0% lopen), 2x zwem + Z2 fiets + 2x Kine-Benen + 2x Upper Body", 7.3, 0, 45, False, True, False),
    (2,  "Fase 0 • Examenblok", "#6366F1", "Blok Week 2", "LT1 basisuithouding Z2 + 2x zwem + 2x Upper Body + 2x Kine-Benen", 8.3, 0, 45, False, True, False),
    (3,  "Fase 0 • Examenblok", "#6366F1", "Examens 1 (di 5 jan)", "Na examen di 5 jan: 90' Zwift ontlading + 2x zwem + 2x Upper + 2x Kine", 8.6, 0, 45, False, True, False),
    (4,  "Fase 0 • Examenblok", "#6366F1", "Examens 2 (ma 11 & vr 15 jan)", "Op beide examendagen 1–1,5u fiets/zwem + 2x zwem + 2x Upper + 2x Kine", 8.6, 0, 45, True,  True, False),
    (5,  "Fase 0 • Examenblok", "#6366F1", "Examens 3 (ma 18 jan)", "Na examen ma 18 jan: 100' Zwift Z2 + 2x zwem + 2x Upper + 2x Kine", 8.8, 0, 45, False, True, False),
    (6,  "Fase 0B • Overgang",  "#8B5CF6", "Laatste Examen (di 26) + Bikefit", "Examen klaar! 105' feestrit di 26 + Bikefit eind jan + 2x zwem -> vakantie za 30", 6.6, 0, 45, True,  True, False),
    (7,  "Fase 0B • Vakantie",  "#64748B", "Vakantie (30 jan – 8 feb)", "Volledig mentaal & fysiek opladen: wandelen, mobiliteit, elastiek-glutes", 1.0, 0, 45, True,  False, True),

    (8,  "Fase 1 • Base 1",     "#06B6D4", "Opstart Kot & 33,33m Bad", "Start op kot (9 feb), 33,33m bad (3x zwem), 2x Upper + 2x Kine-Benen", 10.9, 0, 50, False, False, False),
    (9,  "Fase 1 • Base 1",     "#06B6D4", "Aerobe Motor & Fiets-Labotest", "Fiets-labotest -> zones bijwerken! Lange Z2 ritten wo & zo + 3x zwem + kracht", 12.2, 0, 55, False, False, False),
    (10, "Fase 1 • Base 1",     "#06B6D4", "Base 1 Piek + Mini-Plyo Brug", "3u duurrit + start zachte ITBS mini-plyo brug (pogo hops/landings) richting lopen", 12.7, 0, 55, False, False, False),
    (11, "Fase 1 • Base 1",     "#06B6D4", "Herstelweek 1 (3+1) + Knie Gate", "Supercompensatie (-30%), buitenfietsen maart + mini-plyo & kine Gate-Check!", 8.9,  0, 55, True,  False, False),

    (12, "Fase 2 • Base 2",     "#0EA5E9", "Buiten Aero + R2R Stage 1*", "4iiii buiten + start Stage 1 Walk/Jog (66' totaal, spoorrails + 178 spm!)", 12.7, 1, 60, False, False, False),
    (13, "Fase 2 • Base 2",     "#0EA5E9", "Polderduur & 60g/u Carbs", "Langere aero-blokken, gut-training 60g/u, R2R rustig +13% (75' totaal)", 13.7, 1, 60, False, False, False),
    (14, "Fase 2 • Base 2",     "#0EA5E9", "Base 2 Piek (110 km)", "Eerste 3u50 buitenrit + 3x zwem (7,6 km) + R2R +12% (84' totaal)", 14.5, 1, 65, False, False, False),
    (15, "Fase 2 • Paasweek 1", "#0EA5E9", "Paasvakantie 1 / RvV Cyclo*", "Herstel + optioneel Ronde van Vlaanderen Cyclo za 3 apr op Z2-gemak", 12.5, 1, 65, True,  False, False),

    (16, "Fase 3 • Base 3",     "#3B82F6", "Paasvakantie 2 • Fiets & R2R St.2", "Lesvrij fietsblok (120 km) + vloeiende overgang naar continu Z2 lopen (88')", 14.8, 2, 70, False, False, False),
    (17, "Fase 3 • Base 3",     "#3B82F6", "Aero-Comfort & Continu Z2", "3×20' IM-aero blokken + continu lopen +11% (98' totaal, 40' langste loop)", 14.2, 2, 70, False, False, False),
    (18, "Fase 3 • Base 3",     "#3B82F6", "Base 3 Piek (125 km + Mini-Brick)", "125 km polderrit + 15' mini-brick (loop +13% = 111') + 8,0 km zwem", 15.1, 2, 70, False, False, False),
    (19, "Fase 3 • Base 3",     "#3B82F6", "Herstelweek 3 (3+1)", "Ontladen (-25% volume), frisse knie en benen richting laatste lesweken", 11.2, 2, 70, True,  False, False),
    (20, "Fase 3 • Base 3",     "#3B82F6", "Laatste Volle Lesweek", "Laatste grote voorjaarsprikkel: 128 km + 18' brick (loop +12% boven W18 = 124')", 15.1, 2, 75, False, False, False),

    (21, "Fase 4 • Blok Sem 2", "#6366F1", "Overgang Blok (Slotevent vr 21)", "2x zwem + compact fietsen + knie-veilige loopconsolidatie (105') + 2x Upper", 9.4,  2, 70, False, True, False),
    (22, "Fase 4 • Blok Sem 2", "#6366F1", "Blok Sem 2 • Week 1", "Slim behoud (2x zwem, Sweet Spot + 1u blokrit, loop 112', 2x Upper, 2x Kine)", 9.4,  2, 65, False, True, False),
    (23, "Fase 4 • Blok Sem 2", "#6366F1", "Blok Sem 2 • Week 2 (R2R St.3)", "Vloeiende opbouw (+11% -> 124', langste 54') — nul schokbelasting!", 9.6,  3, 65, False, True, False),
    (24, "Fase 4 • Examens 2",  "#6366F1", "Examens Sem 2 • Start Open Water", "Juni! Eerste wetsuit open water + herstelweek loop (100') + 2x Upper", 9.0,  3, 70, True,  True, False),
    (25, "Fase 4 • Examens 2",  "#6366F1", "Examens Sem 2 • Consolidatie", "2x Open Water + Sweet Spot + rustige loopopbouw (+7% boven W23 = 133')", 9.7,  3, 70, False, True, False),
    (26, "Fase 4 • Examens 2",  "#6366F1", "Examens Sem 2 • Laatste Loodjes", "Open water sighting + 66' vlakke duurloop (+8% = 144') + 2x Upper", 9.9,  3, 70, False, True, False),
    (27, "Fase 4 • Examens 2",  "#6366F1", "Examens Klaar (za 26 jun)!", "Vrij vanaf zondag! 2u30 zomerrit + 75' duurloop (+8% = 155') als kickstart", 11.2, 3, 75, False, True, False),

    (28, "Fase 5 • Zomer Build","#F59E0B", "Zomer Build 1 (Volledig Vrij!)", "3x zwem (8,0 km) + 130 km (3×25' IM-aero!) + 85' duurloop (+10% = 170')", 15.8, 3, 75, False, False, False),
    (29, "Fase 5 • Zomer Build","#F59E0B", "Zomer Build 2 • Specifiek Aero", "142 km (3×30' IM-aero!) + 25' brick + 92' duurloop (+13% = 192') + 80g/u", 17.2, 3, 80, False, False, False),
    (30, "Fase 5 • Zomer Build","#F59E0B", "Zomer Build 3 • Grote Blok", "3,5 km OW + 152 km (3×35' IM-aero!) + 30' brick + 102' loop (+11% = 214')", 18.0, 3, 80, False, False, False),
    (31, "Fase 5 • Herstel/Vak","#F59E0B", "Herstel / Flex Juli-Vakantie*", "Herstelweek (-32% loop = 145', of 1-klik juli-vakantie zonder fiets!)", 12.2, 3, 75, True,  False, False),

    (32, "Fase 5 • Zomer Piek", "#EF4444", "IRONMAN Piek 1 • Damse Vaart Sim", "3,8 km OW + 158 km (3×40' IM-aero!) + 40' brick + 112' loop (+8% = 232') + 2x Upper", 18.8, 4, 80, False, False, False),
    (33, "Fase 5 • Zomer Piek", "#EF4444", "IRONMAN Piek 2 • 2×60' Race-Aero", "3,8 km OW + 165 km (2×60' IM-aero!) + 50' brick + 125' loop (+10% = 255') + 2x Upper", 19.8, 4, 85, False, False, False),
    (34, "Fase 5 • Zomer Piek", "#EF4444", "KONINGINNEWEEK (175 km + 2u20)", "Hoogste volume (~20,5u): 3,8 km OW + 175 km (3×45' aero!) + 60' brick + 2u20 loop (+10%) + 2x Upper", 20.5, 4, 85, False, False, False),

    (35, "Fase 6 • Taper W1",   "#F97316", "Taper Week 1 (-30% • Geen Upper!)", "Start 3-weekse pro-taper! Upper Body eruit, enkel 1x korte isometrische kine, scherpe prikkels", 12.0, 4, 80, True,  False, False),
    (36, "Fase 6 • Taper W2",   "#10B981", "Taper Week 2 (-55% • Nul Kracht!)", "3x scherp zwem + korte IM-wattage blokjes + 0% zware kracht in laatste 12 dagen!", 7.2,  4, 80, True,  False, False),
    (37, "Fase 6 • Race Week",  "#E11D48", "RACE WEEK • Knokke-Heist!", "2x zwem + korte activaties + carb-loading vr/za -> Zo 5 sept: IRONMAN BELGIUM!", 3.0,  4, 85, True,  False, False),
]


def _make_session(week_num, day_offset, discipline, title, duration_min, distance_km,
                  zone_target, blocks, coaching_note, intervals_desc="", is_key=False,
                  knee_flag=False, carbs_g_hr=0):
    dt = START_MONDAY + timedelta(days=(week_num - 1) * 7 + day_offset)
    slug = "".join(ch if ch.isalnum() else "_" for ch in title.lower())[:26].strip("_")
    return {
        "external_id": f"im2027_w{week_num:02d}_d{day_offset}_{discipline}_{slug}",
        "week_num": week_num,
        "date": dt.isoformat(),
        "day_of_week": day_offset,
        "discipline": discipline,  # swim | bike | run | strength | upper | rest | race
        "title": title,
        "duration_min": int(duration_min),
        "distance_km": round(float(distance_km), 2),
        "zone_target": zone_target,
        "blocks": blocks,
        "coaching_note": coaching_note,
        "intervals_desc": intervals_desc,
        "is_key": 1 if is_key else 0,
        "knee_flag": 1 if knee_flag else 0,
        "carbs_g_hr": int(carbs_g_hr),
        "status": "planned",
    }


def _kine_legs_session(week_num, day_offset, variant="A", duration=40, include_plyo=False, iso_only=False):
    if iso_only:
        title = "Taper Kine-Activatie (Isometrisch & Mobiliteit)"
        blocks = (
            "• GEEN excentrische RDL/Nordics meer (voorkomt spierschade/DOMS in de taper!).\n"
            "• Glute-band Clamshells & Monster Walks (2×12/zijde)\n"
            "• Lichte Isometrische Wall Sit (2×30s — peesactivatie zonder vermoeidheid)\n"
            "• Core: Dead Bugs 2×10 + Side Plank 2×25s/zijde + lichte heupmobiliteit"
        )
        note = "Pro-taper regel (Scientific Triathlon): behoud neuromusculaire heupactivatie met nul spierschade."
        return _make_session(week_num, day_offset, "strength", title, duration, 0.0,
                             "RPE 4 • Nul DOMS • Knie <= 1/10", blocks, note, "", is_key=False, knee_flag=True)

    plyo_block = (
        "\n• MINI-PLYO BRUG (enkel als pijn <= 1/10!): 3×20 zachte Pogo Hops (twee benen) + "
        "3×15m lichte A-skips + 2×6 zachte Single-Leg Landingen R/L (knie recht boven teen!)"
    ) if include_plyo else ""

    if variant == "A":
        title = "Kine-Benen A: Glutes, Hamstrings (extra L) & R-Quad" + (" + Mini-Plyo" if include_plyo else "")
        blocks = (
            "• Activatie (6'): Clamshells & Monster Walks met elastiek (3×15/zijde)\n"
            "• Heavy-Slow Resistance — Single-Leg Kettlebell RDL: 3×10 R + 4×10 L (extra set L!)\n"
            "• Slider / Swiss-ball Hamstring Curls: 3×10 (2-op, 1-neer extra accent L)\n"
            "• Isometrische Spanish Squat / Wall Sit: 3×45s (knie-vriendelijk peeswerk)\n"
            "• Gecontroleerde Step-Downs (laag opstapje): 3×10 L + 4×10 R (knie niet naar binnen, pijn <= 2/10!)\n"
            f"• Core: Side Plank 3×35s/zijde{plyo_block}"
        )
        note = (
            "Wetenschappelijke ITBS-revalidatie (Heavy-Slow Resistance + asymmetrie-correctie): "
            "versterkt glute medius, hamstrings (extra L) en R-quad."
            + (" Mini-plyo brug bereidt je pezen optimaal voor op Stage 1 Walk/Jog!" if include_plyo else " STOP/verlicht bij pijn > 3/10 of stijging 24u later!")
        )
    else:
        title = "Kine-Benen B: Heupstabiliteit, Posterior Chain & Core"
        blocks = (
            "• Activatie (6'): Glute Bridge met band 3×15 + Side-lying Hip Abduction 3×15/zijde (zware band)\n"
            "• Zware Hip Thrust / Glute Bridge (barbell/kettlebell): 4×8–10 (Heavy-Slow!)\n"
            "• Nordic Hamstring excentrisch (of RDL dubbel): 3×6–8 gecontroleerd\n"
            "• Voorzichtige korte Copenhagen Adductor (100% pijnvrij R-lies!): 2×20s/zijde\n"
            "• Core stabiliteit: Dead Bugs 3×12 + Pallof Press 3×12/zijde"
        )
        note = "Versterkt heupstabiliteit (voorkomt bekkenkanteling/hip drop & IT-band compressie) los van je Upper Body."
    return _make_session(
        week_num, day_offset, "strength", title, duration, 0.0,
        "RPE 6–7 • Knie <= 3/10", blocks, note, "", is_key=(variant == "A"), knee_flag=True
    )


def _upper_body_session(week_num, day_offset, variant="chest_back", duration=45):
    is_peak = (week_num >= 32)
    sets_main = "3×8–10" if is_peak else "4×8–10"
    sets_acc = "2–3×10" if is_peak else "3×10–12"
    peak_note = " (Piekweek: optioneel inkorten of skippen als je erg moe bent van de 18–20u duur!)" if is_peak else ""
    if variant == "chest_back":
        title = "Upper Body A: Chest & Back"
        blocks = (
            f"• Barbell of Dumbbell Bench Press: {sets_main} (RPE 7–8)\n"
            f"• Pull-ups (of Lat Pulldown): {sets_main} — direct sterk voor zwem-trekkracht!\n"
            f"• Incline Dumbbell Press: {sets_acc}\n"
            f"• Seated Cable Row / Chest-Supported Row: {sets_main} — bovenrug voor 180 km aero!\n"
            f"• Cable Face Pulls (schoudergezondheid): 3×15\n"
            f"• Core finisher: Hanging Leg Raises / Cable Crunch 3×12"
        )
        note = f"Spierbehoud (80 kg) + sterke bovenrug voor 180 km clip-on aero. Belast de R-knie 0%!{peak_note}"
    else:
        title = "Upper Body B: Shoulders & Arms"
        blocks = (
            f"• Seated Dumbbell Overhead Press: {sets_main} (RPE 7–8)\n"
            f"• Lateral Raises: {sets_acc} + Rear Delt Flyes 3×15 (essentieel voor aero-schouders!)\n"
            f"• EZ-Bar / Dumbbell Biceps Curls: {sets_acc} + Hammer Curls 2×12\n"
            f"• Cable Triceps Pushdowns / Overhead Ext.: {sets_acc} — zwem-afzetkracht!\n"
            f"• Dips of Close-Grip Push-ups: 2×10–12\n"
            f"• Rotator Cuff External Rotation (elastiek): 2×15/zijde"
        )
        note = f"Schouder- & armonderhoud voor spiermassa en sterke zwem-finish. Idealiter NA het zwemmen!{peak_note}"
    return _make_session(
        week_num, day_offset, "upper", title, duration, 0.0,
        "RPE 7–8 • Spierbehoud 80 kg", blocks, note, "", is_key=False, knee_flag=False
    )


def _run_session(week_num, day_offset, dur_min, kind="easy", stage=2):
    """
    Genereert exacte, wiskundig gladgestreken ITBS-veilige loopsessies (max +10–14%/wk!).
    kind: 'walkjog' | 'easy' | 'long' | 'brick' | 'race_act'
    """
    itbs_cue = "Cadans 176–182 spm (metronoom op Forerunner 965!) • 'Twee spoorrails' (geen crossover gait) • 100% vlak, géén afdalingen!"

    if kind == "walkjog":
        vj_map = {
            12: "7× (1'15 rustig joggen / 1'45 wandelen)",
            13: "6× (2'00 rustig joggen / 1'30 wandelen)",
            14: "5× (3'15 rustig joggen / 1'15 wandelen)",
            15: "5× (3'15 rustig joggen / 1'15 wandelen) — herstel",
        }
        main = vj_map.get(week_num, "6× (2' jog / 1'30 wandel)")
        dist = round(dur_min * 0.115, 1)
        title = f"Return-to-Run Stage 1 Walk/Jog ({dur_min}')"
        blocks = f"• 5' stevig inwandelen + heupactivatie\n• Hoofdblok: {main}\n• {itbs_cue}\n• 3' uitwandelen"
        note = "ENKEL bij groen licht kine + pijn tijdens én 24u later <= 2/10. Bij >3/10 direct stoppen en vervangen door 45' Z1 fietsen."
        iv = f"- 5m 50% HR\n- {max(10, dur_min-8)}m 64-72% HR\n- 3m 50% HR"
        return _make_session(week_num, day_offset, "run", title, dur_min, dist, "HR < 145 • 178 spm • Spoorrails", blocks, note, iv, is_key=False, knee_flag=True)

    elif kind == "brick":
        dist = round(dur_min * 0.17, 1)
        carbs = 65 if dur_min >= 30 else 0
        title = f"{'Mini-Brick' if dur_min <= 20 else 'Zeedijk IM-Brick'} ({dur_min}' direct na fiets)"
        blocks = (
            f"• Direct binnen 5' na je fietstocht starten\n"
            f"• {dur_min}' continu rustig IM-marathonritme (HR 136–150 bpm){' — test 9 min loop / 1 min wandel + 1 gel/25 min!' if dur_min >= 35 else ''}\n"
            f"• {itbs_cue}"
        )
        note = "Leert je benen & heupen de T2-overgang naar de Zeedijk zonder ITBS-overbelasting."
        iv = f"- {dur_min}m 67-74% HR"
        return _make_session(week_num, day_offset, "run", title, dur_min, dist, "HR 136–150 • IM Brick", blocks, note, iv, is_key=(dur_min >= 25), knee_flag=True, carbs_g_hr=carbs)

    elif kind == "long":
        dist = round(dur_min * 0.17, 1)
        carbs = 70 if dur_min >= 85 else (60 if dur_min >= 65 else 0)
        title = f"{'Lange Zeedijk-Duurloop' if dur_min >= 85 else 'Duurloop Z2'} ({dur_min}') • St.{stage}"
        fuel = f"\n• Racevoeding testen: {carbs}g carbs/u (1 gel/25 min + water) + optioneel 45s wandelen per 20 min!" if carbs else ""
        blocks = (
            f"• 8' heel rustig inlopen (HR < 138 bpm)\n"
            f"• {max(15, dur_min-13)}' steady vlak in LT1/Z2-zone (HR 134–148 bpm){fuel}\n"
            f"• {itbs_cue}\n"
            f"• 5' uitlopen"
        )
        note = "Geleidelijke, knie-veilige uitbouw (max +10–13%/wk, streng gecapt op 2u20 in piekweek conform 80/20 & Friel!)."
        iv = f"- 8m 63-68% HR\n- {max(15, dur_min-13)}m 67-74% HR\n- 5m 60-65% HR"
        return _make_session(week_num, day_offset, "run", title, dur_min, dist, "HR 134–148 • LT1/Z2", blocks, note, iv, is_key=True, knee_flag=True, carbs_g_hr=carbs)

    elif kind == "race_act":
        return _make_session(
            week_num, day_offset, "run", f"Race Week Loop-Activatie ({dur_min}')", dur_min, 4.2,
            "HR < 145 • Licht & Fris",
            f"• 18' superrustig vlak + 4×20s vlotte cadansversnellingen (geen sprint!) + 5' uitlopen\n• {itbs_cue}",
            "Houdt benen elastisch zonder vermoeidheid.", f"- {dur_min}m 66-72% HR", is_key=False, knee_flag=True
        )

    else:  # easy
        dist = round(dur_min * 0.168, 1)
        title = f"Aerobe Duurloop Z2 ({dur_min}') • St.{stage}"
        blocks = (
            f"• 5' rustig inlopen\n"
            f"• {max(12, dur_min-10)}' continu vlak Z2 (HR 130–145 bpm — LT1 basis!)\n"
            f"• {itbs_cue}\n"
            f"• 5' uitlopen"
        )
        note = "Bouwt jouw zwakste schakel (LT1 vetdrempel = 138 bpm) uit op minimale impactbelasting."
        iv = f"- 5m 62-66% HR\n- {max(12, dur_min-10)}m 66-73% HR\n- 5m 60-65% HR"
        return _make_session(week_num, day_offset, "run", title, dur_min, dist, "HR 130–145 • LT1", blocks, note, iv, is_key=False, knee_flag=True)


def generate_all_workouts():
    """Genereert alle pro-geoptimaliseerde trainingen voor alle 37 weken (21 dec 2026 – 5 sep 2027)."""
    sessions = []

    # Exacte gladgestreken loop-matrix (W12–W36): (dinsdag/wo, do/za, lange loop, brick)
    # Gegarandeerd max +10–13.6% week-over-week stijging over het hele jaar!
    RUN_MATRIX = {
        # Stage 1 (Walk/Jog): 66 -> 75 -> 84 -> 56 (herstel)
        12: ("walkjog", 22, 22, 22, 0),
        13: ("walkjog", 25, 25, 25, 0),
        14: ("walkjog", 28, 28, 28, 0),
        15: ("walkjog", 28, 0,  28, 0),
        # Stage 2 (Continu Z2): 88 -> 98 -> 111 (+15' brick) -> 80 (herstel) -> 124 (+18' brick)
        16: ("cont", 26, 28, 34, 0),
        17: ("cont", 28, 30, 40, 0),
        18: ("cont", 28, 30, 38, 15),
        19: ("cont", 25, 25, 30, 0),
        20: ("cont", 30, 32, 44, 18),
        # Blok & Examens Sem 2 (gladde overgang -> Stage 3): 105 -> 112 -> 124 -> 100 (herstel) -> 133 -> 144 -> 155
        21: ("cont", 30, 30, 45, 0),
        22: ("cont", 32, 32, 48, 0),
        23: ("cont", 35, 35, 54, 0),
        24: ("cont", 30, 30, 40, 0),
        25: ("cont", 35, 38, 60, 0),
        26: ("cont", 38, 40, 66, 0),
        27: ("cont", 38, 42, 75, 0),
        # Zomer Build (3+1): 170 -> 192 -> 214 -> 145 (herstel)
        28: ("cont", 40, 45, 85, 0),
        29: ("cont", 40, 35, 92, 25),
        30: ("cont", 42, 40, 102, 30),
        31: ("cont", 35, 35, 75, 0),
        # Zomer Piek (Stage 4): 232 -> 255 -> 280 (langste strikt gecapt op 140' = 2u20!)
        32: ("cont", 45, 35, 112, 40),
        33: ("cont", 45, 35, 125, 50),
        34: ("cont", 45, 35, 140, 60),
        # 3-Weekse Pro Taper: 150 -> 100 -> 25
        35: ("cont", 35, 0,  85, 30),
        36: ("cont", 30, 0,  50, 20),
    }

    for meta in WEEKS_META:
        w, phase, _, title, _, target_h, r2r, carbs, is_rec, is_exam, is_vac = meta
        pool_len = "25m" if w <= 7 else "33,33m"

        # ------------------------------------------------------------------
        # FASE 0: EXAMENBLOK (W1–W5) — Altijd >= 2x zwem + 2x Upper + 2x Kine + 1–2u op examendagen!
        # ------------------------------------------------------------------
        if w == 1:
            sessions += [
                _make_session(w, 0, "swim", "Zwem Techniek & Duur 2.000m (25m)", 45, 2.0, "1:58–2:02/100m • Z2",
                    "• 400m los (200 crawl, 200 pullbuoy)\n• 4×300m steady @ 1:58/100m (30s rust)\n• 400m rustig uit + bilaterale ademhaling",
                    "Houdt jouw sterke december-zwemniveau (1:53–1:59) moeiteloos vast tijdens de blok.",
                    "- 400m 75% Pace\n\n4x\n- 300m 96% Pace\n- 30s rest\n\n- 400m 75% Pace"),
                _kine_legs_session(w, 1, "A", 40),
                _upper_body_session(w, 1, "chest_back", 45),
                _make_session(w, 2, "bike", "Zwift Aerobe Basis Z2 (80')", 80, 36.0, "140–160W (61–70% FTP) • HR < 142",
                    "• 10' opwarmen • 60' steady Z2 op 145–158W (cadans 88–95 rpm — knievriendelijk!) • 10' los",
                    "Direct antwoord op je Nottebohm-labotest: LT1-vetverbranding verbreden met lage HR en soepele cadans.",
                    "- 10m 50-58%\n- 60m 63-69%\n- 10m 50%", is_key=True, carbs_g_hr=45),
                _make_session(w, 3, "swim", "Zwem Tempo-Blokjes 2.000m (25m)", 45, 2.0, "1:53–1:56/100m • CSS",
                    "• 400m los • 6×200m op 1:54–1:56/100m (25s rust) • 400m pullbuoy los",
                    "Efficiënte studiepauze die je Damse Vaart kruissnelheid aanscherpt.",
                    "- 400m 75% Pace\n\n6x\n- 200m 100% Pace\n- 25s rest\n\n- 400m 75% Pace"),
                _make_session(w, 4, "rest", "Kerstdag • Rust & Mobiliteit", 20, 0.0, "Herstel",
                    "• Geniet van Kerst! Optioneel 15–20' lichte heup-/glute-mobiliteit of wandeling.",
                    "Goed herstel is even belangrijk als de training zelf.", ""),
                _kine_legs_session(w, 5, "B", 40),
                _upper_body_session(w, 5, "shoulders_arms", 45),
                _make_session(w, 6, "bike", "Zwift Lange Z2 Duurrit (95')", 95, 43.0, "142–162W • HR 125–142",
                    "• 15' opwarmen • 70' steady Z2 op 145–160W (elke 20' 10' in clip-on aero!) • 10' los",
                    "Rustige aerobe motor + eerste aero-gewenning op de Van Rysel D100. Neem ~45g carbs/u.",
                    "- 15m 52-60%\n- 70m 63-70%\n- 10m 50%", is_key=True, carbs_g_hr=45),
            ]
        elif w == 2:
            sessions += [
                _make_session(w, 0, "bike", "Zwift Sweet Spot Kort (65')", 65, 30.0, "195–205W (85–89% FTP)",
                    "• 12' opwarmen • 2×16' @ 195–205W (cadans 88+ rpm) met 5' herstel • 11' los",
                    "Efficiënte FTP-prikkel tijdens de blok met minimale kniebelasting.",
                    "- 12m 52-65%\n\n2x\n- 16m 85-89%\n- 5m 54%\n\n- 11m 50%", is_key=True),
                _upper_body_session(w, 0, "chest_back", 45),
                _make_session(w, 1, "swim", "Zwem Uithouding 2.200m (25m)", 45, 2.2, "1:57–2:00/100m",
                    "• 400m los • 3×500m steady @ 1:58/100m (40s rust) • 300m pullbuoy rustig",
                    "Rustige lange baantjes bouwen ritme op richting 3,8 km.",
                    "- 400m 75% Pace\n\n3x\n- 500m 97% Pace\n- 40s rest\n\n- 300m 75% Pace"),
                _kine_legs_session(w, 2, "A", 40),
                _make_session(w, 3, "bike", "Zwift Z2 + Aero-Houding (80')", 80, 36.0, "145–160W • HR < 142",
                    "• 10' in • 60' Z2 (3×12' in clip-on aerobars) • 10' uitfietsen",
                    "Oudjaar: sterke aerobe sessie voor hoofd en benen.",
                    "- 10m 52-60%\n- 60m 63-70%\n- 10m 50%", carbs_g_hr=45),
                _make_session(w, 4, "rest", "Nieuwjaarsdag • Rustdag", 0, 0.0, "Volledig herstel",
                    "• Volledige rustdag. Goed slapen richting je eerste examen op di 5 jan!",
                    "Slaap > 7,5–8u is cruciaal voor zowel examenprestatie als herstel.", ""),
                _make_session(w, 5, "swim", "Zwem Techniek & Pull 2.000m (25m)", 42, 2.0, "1:56–2:00/100m • Z2",
                    "• 400m los • 6×200m pullbuoy @ 1:56/100m (25s rust) • 400m los",
                    "Zorgt voor minstens 2× zwemmen per week (0% kniebelasting, top watergevoel!).",
                    "- 400m 75% Pace\n\n6x\n- 200m 98% Pace\n- 25s rest\n\n- 400m 75% Pace"),
                _upper_body_session(w, 5, "shoulders_arms", 45),
                _kine_legs_session(w, 5, "B", 35),
                _make_session(w, 6, "bike", "Zwift Lange Z2 Rit (100')", 100, 45.0, "145–162W • HR < 144",
                    "• 15' opwarmen • 75' steady Z2 (cadans 88–95 rpm) • 10' uitfietsen",
                    "Lange Z2 op zondag; lage stress voor je eerste examen dinsdag.",
                    "- 15m 52-60%\n- 75m 63-70%\n- 10m 50%", is_key=True, carbs_g_hr=50),
            ]
        elif w == 3:
            sessions += [
                _kine_legs_session(w, 0, "A", 40),
                _upper_body_session(w, 0, "chest_back", 45),
                _make_session(w, 1, "bike", "Post-Examen Ontlading: Zwift Z2 Duurrit (90')", 90, 41.0, "145–162W • HR < 144",
                    "• Na examen Financiële intermediatie (09:00–12:00): heerlijk 1,5u hoofd leegmaken!\n• 15' los • 65' steady Z2 (3×12' in aero) • 10' los\n• Slecht geslapen? Kort gerust in naar 50–60'!",
                    "Lange rustige Z2-rit na een examen verlaagt cortisol en bouwt je LT1-basis uit.",
                    "- 15m 52-60%\n- 65m 63-70%\n- 10m 50%", is_key=True, carbs_g_hr=50),
                _make_session(w, 2, "swim", "Zwem Duur 2.400m (25m)", 50, 2.4, "1:56–1:59/100m",
                    "• 400m los • 4×400m @ 1:57/100m (30s rust) • 400m pullbuoy los",
                    "Mooie uithoudingsprikkel halverwege de examenweek.",
                    "- 400m 75% Pace\n\n4x\n- 400m 97% Pace\n- 30s rest\n\n- 400m 75% Pace"),
                _make_session(w, 3, "bike", "Zwift Sweet Spot 3×12' (65')", 65, 30.0, "195–207W (85–90% FTP)",
                    "• 12' opwarmen • 3×12' @ 198W (4' rust @ 125W) • 9' uitfietsen",
                    "Compacte kwaliteitsrit om je FTP scherp te houden tijdens de examens.",
                    "- 12m 52-65%\n\n3x\n- 12m 85-90%\n- 4m 54%\n\n- 9m 50%", is_key=True),
                _make_session(w, 4, "swim", "Zwem CSS-Tempo 2.200m (25m)", 45, 2.2, "1:53–1:56/100m",
                    "• 400m los • 8×200m @ 1:54/100m (20s rust) • 200m los",
                    "Scherpt je kruissnelheid aan (voor je Upper Body B).",
                    "- 400m 75% Pace\n\n8x\n- 200m 100% Pace\n- 20s rest\n\n- 200m 75% Pace"),
                _upper_body_session(w, 4, "shoulders_arms", 45),
                _kine_legs_session(w, 5, "B", 40),
                _make_session(w, 6, "bike", "Zwift Z2 Duurrit (95')", 95, 43.0, "145–160W • HR < 142",
                    "• 15' los • 70' steady Z2 (3×12' in aero) • 10' los",
                    "Sterke zondagrit; morgen PC-examen Applied econometrics!",
                    "- 15m 52-60%\n- 70m 63-70%\n- 10m 50%", is_key=True, carbs_g_hr=50),
            ]
        elif w == 4:
            sessions += [
                _make_session(w, 0, "bike", "Post-Examen Ontlading: Zwift Z2 Rit (90')", 90, 41.0, "142–158W • HR < 142",
                    "• Na PC-examen Applied econometrics (09:00–11:00): 1,5u lekker trappen in Z2!\n• 15' los • 65' steady Z2 (90+ rpm) • 10' los\n• Slecht geslapen? Kort gerust in naar 45–60'!",
                    "Verzet je gedachten direct na het examen zonder diepe vermoeidheid.",
                    "- 15m 52-60%\n- 65m 62-69%\n- 10m 50%", is_key=True, carbs_g_hr=45),
                _kine_legs_session(w, 1, "A", 40),
                _upper_body_session(w, 1, "chest_back", 45),
                _make_session(w, 2, "swim", "Zwem Techniek & Duur 2.200m (25m)", 48, 2.2, "1:57–2:00/100m • Z2",
                    "• 400m los • 4×350m pullbuoy focus lange slag (25s rust) • 400m los",
                    "Watergevoel & schouderuithouding halverwege dubbele examenweek.",
                    "- 400m 75% Pace\n\n4x\n- 350m 96% Pace\n- 25s rest\n\n- 400m 75% Pace"),
                _make_session(w, 3, "bike", "Zwift Cadans & Z2 (60')", 60, 27.0, "142–158W • 90+ rpm",
                    "• 10' los • 40' soepele Z2 op hoge cadans • 10' uitfietsen",
                    "Houdt benen licht richting je examen morgen.",
                    "- 10m 52-60%\n- 40m 62-69%\n- 10m 50%"),
                _make_session(w, 4, "swim", "Post-Examen Lange Zwem 2.800m (60')", 60, 2.8, "1:56–2:00/100m • Z2",
                    "• Na PC-examen Corporate finance (09:00–11:00): een vol uur lekker doorzwemmen!\n• 400m los • 4×500m steady @ 1:58/100m (35s rust) • 400m pullbuoy los\n• Slecht geslapen? Kort in naar 1.800–2.000m!",
                    "Top-ontlading na een pittige examenweek, bouwt direct richting 3,8 km.",
                    "- 400m 75% Pace\n\n4x\n- 500m 97% Pace\n- 35s rest\n\n- 400m 75% Pace", is_key=True),
                _upper_body_session(w, 5, "shoulders_arms", 45),
                _kine_legs_session(w, 5, "B", 40),
                _make_session(w, 6, "bike", "Zwift Z2 Duurrit (85')", 85, 39.0, "142–158W • HR < 140",
                    "• 10' los • 65' ontspannen Z2 • 10' los",
                    "Fris blijven voor examen Machine Learning op maandag!",
                    "- 10m 52-60%\n- 65m 62-69%\n- 10m 50%", is_key=True),
            ]
        elif w == 5:
            sessions += [
                _make_session(w, 0, "bike", "Post-Examen Ontlading: Lange Zwift Z2 (100')", 100, 45.0, "145–162W • HR < 144",
                    "• Na examen Machine learning for business (09:00–12:00): pak lekker 1u40 Z2 op Zwift!\n• 15' los • 75' steady Z2 (3×15' in clip-on aero) • 10' los\n• Slecht geslapen? Kort gerust in naar 60'!",
                    "Nog maar 1 examen te gaan (di 26 jan) — super aerobe rit na de examendruk.",
                    "- 15m 52-60%\n- 75m 63-70%\n- 10m 50%", is_key=True, carbs_g_hr=50),
                _kine_legs_session(w, 1, "A", 40),
                _upper_body_session(w, 1, "chest_back", 45),
                _make_session(w, 2, "bike", "Zwift Sweet Spot 2×18' (65')", 65, 30.0, "195–207W (85–90% FTP)",
                    "• 12' opwarmen • 2×18' @ 198W (5' herstel) • 12' los",
                    "Sterke FTP-prikkel halverwege je laatste blokweek.",
                    "- 12m 52-65%\n\n2x\n- 18m 85-90%\n- 5m 54%\n\n- 12m 50%", is_key=True),
                _make_session(w, 3, "swim", "Zwem Duur 2.500m (25m)", 52, 2.5, "1:56–1:59/100m",
                    "• 400m los • 2×850m steady @ 1:57/100m (45s rust) • 400m pullbuoy los",
                    "Langere ononderbroken blokken richting 3,8 km.",
                    "- 400m 75% Pace\n\n2x\n- 850m 98% Pace\n- 45s rest\n\n- 400m 75% Pace"),
                _make_session(w, 4, "swim", "Zwem CSS-Tempo 2.200m (25m)", 45, 2.2, "1:53–1:56/100m • CSS",
                    "• 400m los • 7×200m @ 1:54/100m (25s rust) • 400m los",
                    "2e zwemsessie van de week — vóór je Upper Body B zodat je armen fris zijn!",
                    "- 400m 75% Pace\n\n7x\n- 200m 100% Pace\n- 25s rest\n\n- 400m 75% Pace"),
                _upper_body_session(w, 4, "shoulders_arms", 45),
                _kine_legs_session(w, 5, "B", 40),
                _make_session(w, 6, "bike", "Zwift Z2 Aero-Duurrit (95')", 95, 44.0, "148–162W • HR < 143",
                    "• 15' opwarmen • 70' steady Z2 (3×15' in aero) • 10' los (50g carbs/u testen)",
                    "Bereidt je houding voor op de bikefit van volgende week!",
                    "- 15m 52-60%\n- 70m 64-70%\n- 10m 50%", is_key=True, carbs_g_hr=50),
            ]

        # ------------------------------------------------------------------
        # FASE 0B: LAATSTE EXAMEN (DI 26) + BIKEFIT + VAKANTIE (W6–W7)
        # ------------------------------------------------------------------
        elif w == 6:
            sessions += [
                _make_session(w, 0, "swim", "Zwem Ontspanning 2.000m (42')", 42, 2.0, "1:58/100m • Easy",
                    "• 2.000m los zwemmen (4×500m easy) — hoofd vrijmaken voor je laatste examen morgen!",
                    "Morgen examenperiode klaar!", "- 2000m 90% Pace"),
                _make_session(w, 1, "bike", "LAATSTE EXAMEN KLAAR! Lange Z2 Feestrit (105')", 105, 48.0, "148–165W • HR < 145",
                    "• Na laatste examen Macroeconomic policy (09:00–11:00): heerlijke 1u45 ontladingsrit!\n• 15' los • 80' steady Z2 • 10' los • 50g carbs/u\n• Slecht geslapen? Kort gerust in naar 60'!",
                    "Proficiat met het einde van de examens!",
                    "- 15m 52-60%\n- 80m 64-71%\n- 10m 50%", is_key=True, carbs_g_hr=50),
                _kine_legs_session(w, 2, "A", 40),
                _upper_body_session(w, 2, "chest_back", 45),
                _make_session(w, 3, "bike", "Bikefit Giant Propel + Testrit (65')", 65, 29.0, "135–155W • Positie-check",
                    "• BIKEFIT-DAG (eind jan)! Bespreek: R-ITBS (zadelhoogte, cleat-float/Q-factor) + clip-on aero reach (bovenrug).\n• Daarna 50–65' rustig Z2 testen in je nieuwe positie!",
                    "Na deze bikefit kan je jouw 4iiii powermeter bestellen op de juiste cranklengte!",
                    "- 65m 58-67%", is_key=True),
                _make_session(w, 4, "swim", "Zwem Doorzwemmen 2.600m (52')", 52, 2.6, "1:56–1:59/100m",
                    "• 400m los • 5×350m @ 1:56/100m (25s rust) • 450m pullbuoy los",
                    "2e zwem deze week — lekker sterk voor je vakantie morgen.",
                    "- 400m 75% Pace\n\n5x\n- 350m 99% Pace\n- 25s rest\n\n- 450m 78% Pace"),
                _upper_body_session(w, 4, "shoulders_arms", 45),
                _make_session(w, 5, "rest", "Vertrek Vakantie (za 30 jan)", 20, 0.0, "Actieve rust",
                    "• Vakantie 30 jan – 8 feb: geen verplichte duurtraining. Neem een kine-elastiek mee!",
                    "Geniet 100% — vanaf 9 feb schakelen we door naar echte IRONMAN-opbouw!", ""),
                _make_session(w, 6, "rest", "Vakantie • Wandelen & Opladen", 20, 0.0, "Actieve rust",
                    "• Lekker wandelen / buiten bewegen. Optioneel 10' glute-activatie met elastiek.",
                    "Mentale frisheid wint een IRONMAN.", ""),
            ]
        elif w == 7:
            for d in range(7):
                if d in (1, 4):
                    sessions.append(_make_session(w, d, "strength", "Vakantie Mini-Kine (20' Elastiek)", 20, 0.0, "Licht • Pijnvrij",
                        "• Clamshells 3×15, Monster walks 3×15, Glute bridges 3×15, Side plank 2×30s + Push-ups 3×15",
                        "Houdt glutes & bovenlichaam wakker tijdens de vakantie.", "", knee_flag=True))
                elif d == 5:
                    sessions.append(_make_session(w, d, "rest", "Gelukkige 23e Verjaardag Axel! 🎉", 0, 0.0, "Feest & Rust",
                        "• Geniet van je verjaardag en laatste vakantiedagen!",
                        "Volgende week start jouw nieuwe semester op kot en begint de echte bouw!", ""))
                else:
                    sessions.append(_make_session(w, d, "rest", "Vakantie • Wandelen & Herstel", 20, 0.0, "Actieve rust",
                        "• Vrij bewegen / wandelen. Laat knie en pezen volledig tot rust komen.",
                        "Volgende week starten we fris aan Fase 1 (Base 1)!", ""))

        # ------------------------------------------------------------------
        # FASE 1: BASE 1 (W8–W11: 8 feb – 7 mrt 2027) — 3x zwem (2x in herstel W11), Mini-Plyo in W10–W11!
        # ------------------------------------------------------------------
        elif w in (8, 9, 10, 11):
            sun_bike_min = {8: 135, 9: 165, 10: 185, 11: 120}[w]
            wed_bike_min = {8: 105, 9: 130, 10: 145, 11: 90}[w]
            swim_km = {8: 2.2, 9: 2.5, 10: 2.7, 11: 2.2}[w]
            plyo = (w in (10, 11))

            sessions.append(_make_session(
                w, 0, "swim", f"Middagzwem Duur ({pool_len}) — {int(swim_km*1000)}m", int(swim_km * 20), swim_km,
                "1:56–2:00/100m • Z2",
                f"• 400m los\n• {int((swim_km-0.8)*1000)}m in blokken van 400m @ 1:57/100m (30s rust)\n• 400m rustig uit",
                "Past exact in je vrije blok maandag 10:30–16:00 op kot! 33,33m bad: 3 baantjes = 100m.",
                f"- 400m 75% Pace\n- {int((swim_km-0.8)*1000)}m 97% Pace\n- 400m 75% Pace"
            ))
            sessions.append(_kine_legs_session(w, 0, "A", 40, include_plyo=plyo))

            if w == 9:
                sessions.append(_make_session(
                    w, 1, "bike", "Fiets-Labotest (Nottebohm / Sportmedisch)", 75, 30.0, "Maximaletest • Zones bepalen!",
                    "• Sportmedische inspanningstest op de fiets (gepland in februari!).\n• Vul na de test je nieuwe Fiets-LT1, Fiets-LT2 en FTP direct in onder 'Instellingen'!",
                    "Hiermee kalibreren we al jouw watt- en hartslagzones voor de rest van 2027 tot op de watt nauwkeurig!",
                    "- 75m 65-95%", is_key=True
                ))
            else:
                ss_rep = "3×12'" if w == 8 else ("3×15'" if w == 10 else "2×10'")
                sessions.append(_make_session(
                    w, 1, "bike", f"Zwift Sweet Spot {ss_rep} (65')", 65, 30.0, "195–208W (85–90% FTP)",
                    f"• 12' opwarmen • {ss_rep} @ 85–90% FTP (88–95 rpm, deels in aero!) met 4' los • 10' uitfietsen",
                    "Compacte kwaliteitsrit op dinsdag (< 70 min, hoge opbrengst).",
                    "- 12m 52-65%\n\n3x\n- 12m 86-90%\n- 4m 54%\n\n- 10m 50%", is_key=True
                ))
            sessions.append(_upper_body_session(w, 1, "chest_back", 45))

            sessions.append(_make_session(
                w, 2, "bike", f"Woensdag Z2 Aero-Duurrit ({wed_bike_min}')", wed_bike_min, round(wed_bike_min * 0.46, 1),
                "145–165W (63–72% FTP) • HR < 144",
                f"• 15' opwarmen • {wed_bike_min-25}' steady Z2 met 3×15'–20' in clip-on aerobars • 10' los • Oefen {carbs}g carbs/u",
                "Vrije woensdag: bouwt een enorme aerobe basis én aero-comfort op.",
                f"- 15m 52-60%\n- {wed_bike_min-25}m 64-72%\n- 10m 50%", is_key=True, carbs_g_hr=carbs
            ))
            if not is_rec:
                sessions.append(_make_session(
                    w, 2, "swim", f"Woensdag Zwem Techniek ({pool_len}) — 1.800m", 40, 1.8, "1:58–2:02/100m • Z1–Z2",
                    "• 300m los • 6×100m techniek (catch-up / vingertop-sleep) • 600m pullbuoy rustig • 300m los",
                    "Heerlijke tweede sessie op je vrije woensdag.", "- 1800m 88% Pace"
                ))

            sessions.append(_kine_legs_session(w, 3, "B", 40))
            if not is_rec:
                sessions.append(_make_session(
                    w, 3, "bike", "Donderdag Z1–Z2 Cadansrit (55')", 55, 25.0, "135–155W • 90–95 rpm",
                    "• 55' soepel draaien op hoge cadans — geen zware verzetten (R-knie vriendelijk!).",
                    "Extra aerobe minuten zonder vermoeidheid.", "- 55m 58-67%"
                ))

            sessions.append(_make_session(
                w, 4, "swim", f"Vrijdag Ochtendzwem CSS ({pool_len}) — {int((swim_km-0.2)*1000)}m", int((swim_km-0.2)*20), round(swim_km-0.2, 1),
                "1:52–1:56/100m • Tempo",
                f"• 400m opwarmen • 8×200m @ 1:53–1:55/100m (20s rust) • 300m uit",
                "Ochtendzwem met frisse armen vóór je Upper Body B en je les van 13:00!",
                "- 400m 75% Pace\n\n8x\n- 200m 100% Pace\n- 20s rest\n\n- 300m 75% Pace", is_key=True
            ))
            sessions.append(_upper_body_session(w, 4, "shoulders_arms", 45))

            sessions.append(_make_session(
                w, 5, "rest", "Zaterdag Werkdag (8–17u) • Herstel", 20, 0.0, "Max 1u • Geen intensiteit",
                "• Werkdag 08:00–17:00. Bewust rustdag! Avond evt. 15' mobiliteit & goed slapen.",
                "Beschermt je energie voor de lange zondagsrit morgen!", ""
            ))

            sessions.append(_make_session(
                w, 6, "bike", f"Zondag Lange Duurrit ({sun_bike_min}' • {'Buiten!' if w == 11 else 'Zwift/Buiten'})",
                sun_bike_min, round(sun_bike_min * 0.47, 1),
                "148–168W (64–73% FTP) • HR 128–146",
                f"• 20' los • {sun_bike_min-30}' steady Z2 met 2×20' op IM-tempo (70–74% FTP) in clip-on aero • 10' los • {carbs}g carbs/u",
                f"{'Eerste mooie buitenrit van maart met je 4iiii powermeter!' if w == 11 else 'Bouwt de dieselmotor voor 180 km vlak.'}",
                f"- 20m 55-62%\n- {sun_bike_min-30}m 64-73%\n- 10m 50%", is_key=True, carbs_g_hr=carbs
            ))

        # ------------------------------------------------------------------
        # FASE 2 & 3: BASE 2, PAASVAKANTIE & BASE 3 (W12–W20) — Gladde ITBS R2R curve + 3x zwem!
        # ------------------------------------------------------------------
        elif 12 <= w <= 20:
            sun_min = {12: 195, 13: 215, 14: 230, 15: 180, 16: 240, 17: 220, 18: 250, 19: 150, 20: 255}[w]
            wed_min = {12: 120, 13: 135, 14: 150, 15: 105, 16: 175, 17: 135, 18: 150, 19: 95, 20: 145}[w]
            swim_long = {12: 2.6, 13: 2.8, 14: 3.0, 15: 2.2, 16: 3.0, 17: 3.0, 18: 3.2, 19: 2.4, 20: 3.2}[w]
            rmode, r_d1, r_d2, r_long, r_brick = RUN_MATRIX[w]

            sessions.append(_make_session(
                w, 0, "swim", f"Maandag Zwem Duur ({pool_len}) — {int(swim_long*1000)}m", int(swim_long*20), swim_long,
                "1:55–1:59/100m • Z2",
                f"• 400m los • {int((swim_long-0.8)*1000)}m in 400m blokken @ 1:56/100m (30s rust) • 400m pullbuoy los",
                "Bouwt rustig naar de 3,0–3,2 km grens op een comfortabel tempo.",
                f"- 400m 75% Pace\n- {int((swim_long-0.8)*1000)}m 98% Pace\n- 400m 75% Pace"
            ))
            sessions.append(_kine_legs_session(w, 0, "A", 40))

            sessions.append(_make_session(
                w, 1, "bike", "Dinsdag Tempo / Sweet Spot Aero (75')", 75, 36.0, "185–205W (80–89% FTP)",
                "• 15' los • 3×15' op 82–88% FTP (minimaal 10' per blok in clip-on aero!, 4' rust) • 8' los",
                "Verhoogt je duurzame wattage op vlakke polderwegen in slechts 75 min.",
                "- 15m 55-64%\n\n3x\n- 15m 82-88%\n- 4m 55%\n\n- 8m 50%", is_key=True, carbs_g_hr=60
            ))
            sessions.append(_upper_body_session(w, 1, "chest_back", 45))
            if r_d1 > 0:
                sessions.append(_run_session(w, 1, r_d1, "walkjog" if rmode == "walkjog" else "easy", r2r))

            sessions.append(_make_session(
                w, 2, "bike", f"Woensdag Polder-Aero Duurrit ({wed_min}')", wed_min, round(wed_min * 0.48, 1),
                "152–172W (66–75% FTP) • Aero",
                f"• 20' los • {wed_min-30}' vlakke polders met 3×25' aaneengesloten in aero @ 68–74% FTP • 10' los • {carbs}g carbs/u!",
                "Specifieke poldertraining: zijwind verdragen en ontspannen in aero eten/drinken.",
                f"- 20m 55-62%\n\n3x\n- 25m 68-74%\n- 5m 58%\n\n- {max(10, wed_min-120)}m 62-68%\n- 10m 50%", is_key=True, carbs_g_hr=carbs
            ))
            sessions.append(_make_session(
                w, 2, "swim", f"Woensdag Zwem Pull & Techniek ({pool_len}) — 2.000m", 42, 2.0, "1:57/100m • Z2",
                "• 400m los • 4×300m pullbuoy (hoge elleboog & romprotatie) • 400m los",
                "Ideale 2e sessie op je vrije woensdag.", "- 2000m 92% Pace"
            ))

            if r_d2 > 0:
                sessions.append(_run_session(w, 3, r_d2, "walkjog" if rmode == "walkjog" else "easy", r2r))
            sessions.append(_kine_legs_session(w, 3, "B", 40))

            sessions.append(_make_session(
                w, 4, "swim", f"Vrijdag Ochtendzwem Tempo ({pool_len}) — {int((swim_long-0.4)*1000)}m", int((swim_long-0.4)*19), round(swim_long-0.4, 1),
                "1:52–1:56/100m • CSS",
                f"• 400m los • 2×800m @ 1:54–1:56/100m (40s rust) + elke 6e slag sighting! • 300m los",
                "Simuleert het lange ritme van de Damse Vaart (voor je Upper Body B).",
                "- 400m 75% Pace\n\n2x\n- 800m 99% Pace\n- 40s rest\n\n- 300m 75% Pace", is_key=True
            ))
            sessions.append(_upper_body_session(w, 4, "shoulders_arms", 45))

            if w == 15:
                sessions.append(_make_session(
                    w, 5, "bike", "Optioneel: Ronde van Vlaanderen Cyclo (op Z2-gemak!)", 210, 95.0,
                    "Z2 • Plezier • Licht verzet op hellingen!",
                    "• Optionele voorjaarsklassieker op het gemak (75–120 km).\n• LET OP R-KNIE: schakel op hellingen superlicht (cadans > 80 rpm)!",
                    "Vervangt de lange zondagsrit als je meedoet!", "- 210m 62-72%", is_key=True, knee_flag=True, carbs_g_hr=65
                ))
            else:
                sessions.append(_make_session(
                    w, 5, "rest", "Zaterdag Werkdag (8–17u) • Herstel", 20, 0.0, "Max 1u • Easy",
                    "• Werkdag 08:00–17:00. Volledig herstel voor de koninginnenrit morgen.",
                    "Frisse benen bewaren voor zondag.", ""
                ))

            # Zondag: Koninginnenrit + Mini-Brick (W18/W20) + Lange Duurloop (W16-20 op za/zo gespreid of do/zo!)
            if w == 15:
                sessions.append(_make_session(
                    w, 6, "bike", "Zondag Herstelrit (of 3u Z2 als geen RvV)", 90, 40.0, "130–150W • Z1–Z2",
                    "• Deed je gisteren RvV? Houd het bij 60–90' los herstel! Geen RvV? Rijd 2u45–3u Z2.",
                    "Herstelweek 2 — supercompensatie richting het paas-fietsblok.", "- 90m 56-65%"
                ))
            else:
                sessions.append(_make_session(
                    w, 6, "bike", f"Zondag Koninginnenrit Polders ({sun_min}' • ~{int(sun_min*0.49)} km)",
                    sun_min, round(sun_min * 0.49, 1),
                    "155–175W (67–75% FTP) • Aero",
                    f"• 25' los • 3×25' IM-race wattage (70–74% FTP) in aero (10' Z2 tussenin) + resterend steady Z2 • 15' los • {carbs}g carbs/u!",
                    "Bouwt jouw 180 km motor + gut-tolerantie met echte IM-race blokken.",
                    f"- 25m 55-62%\n\n3x\n- 25m 70-74%\n- 10m 62%\n\n- {max(20, sun_min-145)}m 64-70%\n- 15m 50%",
                    is_key=True, carbs_g_hr=carbs
                ))
            if r_brick > 0:
                sessions.append(_run_session(w, 6, r_brick, "brick", r2r))
                # Zet de langere duurloop in brick-weken op donderdag (zodat zo niet 2x loopt!)
                sessions.append(_run_session(w, 4, r_long, "long", r2r))
            elif r_long > 0:
                sessions.append(_run_session(w, 6, r_long, "walkjog" if rmode == "walkjog" else "long", r2r))

        # ------------------------------------------------------------------
        # FASE 4: BLOK & EXAMENS SEMESTER 2 (W21–W27) — Altijd 2x zwem, gladde loopcurve, 2x Upper, 1-2u examendag-opties!
        # ------------------------------------------------------------------
        elif 21 <= w <= 27:
            is_ow = (w >= 24)
            _, r_d1, r_d2, r_long, _ = RUN_MATRIX[w]

            sessions.append(_make_session(
                w, 0, "swim", f"Zwem {'Open Water Wetsuit!' if is_ow else 'Middagzwem'} ({'2.600m' if is_ow else '2.200m'})",
                50 if is_ow else 45, 2.6 if is_ow else 2.2, "1:55–1:59/100m • Z2",
                "• " + ("Wetsuit aan! 400m los + 1.800m continu met sighting + 400m los"
                        if is_ow else "400m los • 3×500m @ 1:56/100m (30s rust) • 300m los"),
                "Heerlijke ontlading tijdens de examens — " + ("eerste openwatergewenning richting Damse Vaart!" if is_ow else "behoudt zwemgevoel."),
                "- 2400m 96% Pace", is_key=is_ow
            ))
            sessions.append(_upper_body_session(w, 0, "chest_back", 40))

            sessions.append(_make_session(
                w, 1, "bike", "Blok / Post-Examen Fiets: Sweet Spot Aero (75')", 75, 36.0, "190–208W (82–90% FTP)",
                "• 15' los • 2×20' @ 84–89% FTP in aero (5' los) • 15' uitfietsen\n• Slecht geslapen na examen? Maak er rustige 55' Z2 van!",
                "Behoudt ~100% van je FTP tijdens de examens met minimale tijd.",
                "- 15m 55-64%\n\n2x\n- 20m 84-89%\n- 5m 55%\n\n- 15m 50%", is_key=True, carbs_g_hr=60
            ))

            sessions.append(_run_session(w, 2, r_d1, "easy", r2r))
            sessions.append(_kine_legs_session(w, 2, "A", 35))

            # Do: Post-examen optie 60' Z2 Fiets (inkortbaar of uit te breiden naar 90' op examendag!)
            sessions.append(_make_session(
                w, 3, "bike", "Donderdag Z2 Post-Examen / Ontladingsrit (60–90')", 65, 31.0, "152–170W • HR < 145",
                "• 65' ontspannen Z2 (mag op een examendag gerust uitgebreid worden naar 90–110' om je hoofd leeg te rijden!).",
                "Flexibele blok- & examendag-ontlading.", "- 65m 65-72%", carbs_g_hr=65
            ))

            if w == 21:
                sessions.append(_make_session(
                    w, 4, "swim", "Vrijdag Ochtendzwem (voor Slotevent 12:30!) — 2.000m", 40, 2.0, "1:55/100m • CSS",
                    "• 300m los • 7×200m @ 1:54/100m (20s rust) • 300m los (ochtend vóór Slotevent Integratieproject 12:30–18:00).",
                    "Garandeert minstens 2× zwemmen ook in de Slotevent-week!", "- 2000m 98% Pace"
                ))
                sessions.append(_upper_body_session(w, 4, "shoulders_arms", 40))
            else:
                sessions.append(_make_session(
                    w, 4, "swim", f"Zwem {'Open Water' if is_ow else 'CSS'} (45')", 45, 2.2, "1:54–1:58/100m",
                    "• 400m los • 7×200m @ 1:54/100m (20s rust) • 400m los",
                    "2e zwemsessie van de week — vóór je Upper Body B!",
                    "- 400m 75% Pace\n\n7x\n- 200m 100% Pace\n- 20s rest\n\n- 400m 75% Pace"
                ))
                sessions.append(_upper_body_session(w, 4, "shoulders_arms", 40))

            sessions.append(_kine_legs_session(w, 5, "B", 35))
            sessions.append(_run_session(w, 5, r_d2, "easy", r2r))

            sun_b = 150 if w == 27 else (115 if w == 21 else 100)
            sessions.append(_make_session(
                w, 6, "bike", f"Zondag Z2 Polderrit ({sun_b}'{' — EXAMENS KLAAR!' if w == 27 else ''})",
                sun_b, round(sun_b * 0.49, 1), "155–175W • HR < 146",
                f"• 15' los • {sun_b-25}' steady Z2 buiten in aero • 10' los • Oefen {carbs}g carbs/u",
                "Frisse buitenlucht + behoud 180 km basis.",
                f"- 15m 55-62%\n- {sun_b-25}m 66-74%\n- 10m 50%", is_key=True, carbs_g_hr=carbs
            ))
            sessions.append(_run_session(w, 6, r_long, "long", r2r))

        # ------------------------------------------------------------------
        # FASE 5: ZOMER BUILD & PIEK (W28–W34) — Expliciete IM-Aero blokken, 3x zwem, 2x Upper (ook in Piek!)
        # ------------------------------------------------------------------
        elif 28 <= w <= 34:
            sun_bike = {28: 260, 29: 285, 30: 305, 31: 180, 32: 315, 33: 330, 34: 350}[w]
            wed_bike = {28: 150, 29: 165, 30: 180, 31: 110, 32: 180, 33: 185, 34: 195}[w]
            ow_dist = {28: 3.0, 29: 3.2, 30: 3.5, 31: 2.5, 32: 3.8, 33: 3.8, 34: 3.8}[w]
            aero_spec = {
                28: ("3×25' @ 70–74% FTP in aero (10' Z2)", "3x\n- 25m 70-74%\n- 10m 62%"),
                29: ("3×30' @ 70–74% FTP in aero (10' Z2)", "3x\n- 30m 70-74%\n- 10m 62%"),
                30: ("3×35' @ 70–74% FTP in aero (10' Z2)", "3x\n- 35m 70-74%\n- 10m 62%"),
                31: ("2×25' @ 68–72% FTP in aero (herstelweek)", "2x\n- 25m 68-72%\n- 10m 60%"),
                32: ("3×40' @ 70–73% FTP in aero (2u totaal race-wattage!)", "3x\n- 40m 70-73%\n- 10m 62%"),
                33: ("2×60' @ 70–73% FTP in aero (lange Knokke-Heist blokken!)", "2x\n- 60m 70-73%\n- 15m 62%"),
                34: ("3×45' @ 69–73% FTP in aero (2u15 op exact race-wattage!)", "3x\n- 45m 69-73%\n- 12m 62%"),
            }[w]
            _, r_d1, r_d2, r_long, r_brick = RUN_MATRIX[w]

            # Ma: Open Water Damse Vaart Sim + Kine-Benen A
            sessions.append(_make_session(
                w, 0, "swim", f"Open Water Damse Vaart Sim ({ow_dist:.1f} km)", int(ow_dist * 20), ow_dist,
                "1:55–1:59/100m • Wetsuit",
                f"• 400m los in wetsuit\n• {int((ow_dist-0.6)*1000)}m continu op race-ritme (1:56/100m), elke 8 slagen sighting\n• 200m los",
                f"{'VOLLEDIGE 3,8 KM RACE-AFSTAND! Bouwt 100% vertrouwen voor de Damse Vaart.' if ow_dist >= 3.8 else 'Bouwt vloeiend op richting 3,8 km open water.'}",
                f"- {int(ow_dist*1000)}m 97% Pace", is_key=(ow_dist >= 3.5)
            ))
            sessions.append(_kine_legs_session(w, 0, "A", 30 if w >= 32 else 35))

            # Di: IM Race-Tempo Fiets + Upper Body A (Chest & Back) + Aerobe Loop 1
            sessions.append(_make_session(
                w, 1, "bike", f"Dinsdag IM-Tempo Aero ({85 if not is_rec else 60}')", 85 if not is_rec else 60,
                42.0 if not is_rec else 29.0, "175–195W (75–84% FTP) • Aero",
                "• 15' los • 3×20' @ 76–82% FTP continu in clip-on aero (5' los) • 10' los",
                "Maakt je race-wattage (68–73% FTP) mentaal en fysiek 'makkelijk' aanvoelend!",
                "- 15m 55-64%\n\n3x\n- 20m 76-82%\n- 5m 55%\n\n- 10m 50%", is_key=True, carbs_g_hr=75
            ))
            sessions.append(_upper_body_session(w, 1, "chest_back", 40))
            sessions.append(_run_session(w, 1, r_d1, "easy", r2r))

            # Wo: Midweekse Polderrit + Techniekzwem
            sessions.append(_make_session(
                w, 2, "bike", f"Woensdag Polder-Aero ({wed_bike}' • ~{int(wed_bike*0.50)} km)",
                wed_bike, round(wed_bike * 0.50, 1), "160–180W (68–75% FTP)",
                f"• 20' los • {wed_bike-35}' polderwegen in aero (constant vermogen tegen wind!) • 15' los • {carbs}g carbs/u!",
                "Grote midweekse uithoudingsprikkel + gut-training naar IRONMAN-niveau.",
                f"- 20m 55-62%\n- {wed_bike-35}m 68-75%\n- 15m 50%", is_key=True, carbs_g_hr=carbs
            ))
            sessions.append(_make_session(
                w, 2, "swim", "Woensdag Zwem Herstel/Techniek — 2.200m", 44, 2.2, "1:58/100m • Easy",
                "• 400m los • 1.400m pullbuoy rustige lange slag • 400m los",
                "Houdt zwemvolume op 8–9 km/week in de zomer.", "- 2200m 92% Pace"
            ))

            # Do: Lange Zeedijk-Duurloop (72u vóór zondag-brick -> optimale pees-herstelspreiding!) + Kine B (t/m W33)
            sessions.append(_run_session(w, 3, r_long, "long", r2r))
            if not is_rec and w <= 33:
                sessions.append(_kine_legs_session(w, 3, "B", 30))

            # Vr: Zwem Race-Ritme + Upper Body B (Shoulders & Arms NA zwem!) + Korte easy loop 2
            sessions.append(_make_session(
                w, 4, "swim", "Vrijdag Zwem Race-Ritme — 2.800m", 55, 2.8, "1:53–1:56/100m",
                "• 400m los • 5×400m @ 1:54/100m (25s rust) • 400m los",
                "Stabiel tempo vasthouden met vermoeide benen van donderdag.",
                "- 400m 75% Pace\n\n5x\n- 400m 100% Pace\n- 25s rest\n\n- 400m 75% Pace"
            ))
            sessions.append(_upper_body_session(w, 4, "shoulders_arms", 40))
            if r_d2 > 0:
                sessions.append(_run_session(w, 4, r_d2, "easy", r2r))

            # Za: Werkdag / Pre-Brick Rust
            sessions.append(_make_session(
                w, 5, "rest", "Zaterdag Werkdag / Pre-Brick Rust", 0, 0.0, "Volledig Herstel",
                "• Werkdag 08:00–17:00. Avond extra koolhydraten eten, bidons (2×950ml + achterzadel) & gels klaarleggen!",
                "Zorgt dat je fris aan de koninginnenrit + brick van zondag begint.", ""
            ))

            # Zo: KONINGINNENRIT MET EXPLICIETE IM-RACE AERO-BLOKKEN + BRICK!
            sessions.append(_make_session(
                w, 6, "bike", f"Zondag IM Polder-Simulatie ({sun_bike}' • ~{int(sun_bike*0.50)} km)",
                sun_bike, round(sun_bike * 0.50, 1), "162–182W (69–74% FTP) • Aero",
                f"• 25' rustig losrijden\n• HOOFDBLOK: {aero_spec[0]}\n• Resterende tijd steady Z2 in aero • 15' los\n• Verplichte racevoeding: {carbs}g carbs/u + 650–800 mg natrium/u!",
                "Pro-specifieke race-simulatie (conform 80/20 & Friel): traint exact je Knokke-Heist race-wattage & maag!",
                f"- 25m 55-62%\n\n{aero_spec[1]}\n\n- 60m 64-70%\n- 15m 50%",
                is_key=True, carbs_g_hr=carbs
            ))
            if r_brick > 0:
                sessions.append(_run_session(w, 6, r_brick, "brick", r2r))

        # ------------------------------------------------------------------
        # FASE 6: 3-WEEKSE PRO TAPER (W35, W36, W37) -> 5 SEPTEMBER 2027!
        # GEEN Upper Body in W35–W37! GEEN zware kracht in de laatste 12 dagen! Altijd >= 2-3x zwem!
        # ------------------------------------------------------------------
        elif w == 35:
            _, r_d1, _, r_long, r_brick = RUN_MATRIX[35]
            sessions += [
                _make_session(w, 0, "swim", "Open Water Taper — 2.800m", 56, 2.8, "1:54–1:57/100m • Wetsuit",
                    "• 400m los • 4×500m op race-ritme (30s rust, sighting) • 400m los",
                    "Start van de 3-weekse pro-taper (-30% volume). Upper Body stopt vanaf nu voor 100% zwem-/aero-frisheid!",
                    "- 400m 75% Pace\n\n4x\n- 500m 98% Pace\n- 30s rest\n\n- 400m 75% Pace"),
                _kine_legs_session(w, 0, "A", 25, iso_only=True),
                _make_session(w, 1, "bike", "Taper W1 Fiets: IM-Race Scherpte (75')", 75, 37.0, "165–185W (70–76% FTP)",
                    "• 15' los • 3×15' @ 72–76% FTP in aero (5' los) • 5' uitfietsen",
                    "Frequentie & race-gevoel blijven hoog, duur zakt flink (Bosquet taper-wetenschap).",
                    "- 15m 55-62%\n\n3x\n- 15m 72-76%\n- 5m 54%\n\n- 5m 50%", is_key=True, carbs_g_hr=75),
                _run_session(w, 1, r_d1, "easy", 4),
                _make_session(w, 2, "bike", "Woensdag Polder-Aero Taper (125' • ~62 km)", 125, 62.0, "155–175W • Z2/IM",
                    "• 20' los • 2×30' op race-wattage in aero (10' los) • 35' los • 75g carbs/u",
                    "Laatste stevige midweekse rit.", "- 20m 55-62%\n\n2x\n- 30m 70-74%\n- 10m 58%\n\n- 25m 55%", carbs_g_hr=75),
                _make_session(w, 2, "swim", "Woensdag Zwem Techniek — 2.200m", 44, 2.2, "1:56/100m • Soepel",
                    "• 400m los • 1.400m pullbuoy ontspannen • 400m los", "Houdt frequentie op 3×/wk.", "- 2200m 94% Pace"),
                _run_session(w, 3, r_long, "long", 4),
                _make_session(w, 4, "swim", "Vrijdag Zwem Race-Ritme — 2.500m", 50, 2.5, "1:53–1:56/100m",
                    "• 400m los • 4×400m @ 1:54/100m (25s rust) • 500m los", "Scherp & fris.", "- 2500m 98% Pace"),
                _make_session(w, 5, "rest", "Zaterdag Werkdag • Volledig Herstel", 0, 0.0, "Herstel",
                    "• Werkdag 08:00–17:00 + goed slapen (8–9u!).", "Taper = supercompensatie opbouwen.", ""),
                _make_session(w, 6, "bike", "Zondag Taper-Rit (185' • ~92 km) + 30' Brick", 185, 92.0, "160–178W (69–74% FTP)",
                    "• 20' los • 2×40' @ 70–73% FTP in aero (10' los) • 65' steady Z2 • 80g carbs/u",
                    "Laatste 3u-rit exact 2 weken voor Knokke-Heist!",
                    "- 20m 55-62%\n\n2x\n- 40m 70-73%\n- 10m 60%\n\n- 65m 62-68%", is_key=True, carbs_g_hr=80),
                _run_session(w, 6, r_brick, "brick", 4),
            ]
        elif w == 36:
            _, r_d1, _, r_long, r_brick = RUN_MATRIX[36]
            sessions += [
                _make_session(w, 0, "swim", "Open Water Taper — 2.400m", 48, 2.4, "1:54–1:57/100m • Wetsuit",
                    "• 400m los • 4×400m op race-ritme (30s rust, sighting) • 400m los",
                    "Volume -55%, 0% zware kracht meer in de laatste 12 dagen!", "- 2400m 98% Pace"),
                _make_session(w, 0, "rest", "Lichte Mobiliteit & Elastiek (15' — laatste krachtprikkel!)", 15, 0.0, "Nul spierschade",
                    "• Enkel 15' lichte mobiliteit & glute-band activatie (géén gewichten of excentrische squats/RDL meer!).",
                    "Exact volgens Scientific Triathlon taper: 10–14 dagen geen traditionele kracht meer.", ""),
                _make_session(w, 1, "bike", "Taper W2 Fiets: Korte Race-Prikkel (65')", 65, 32.0, "165–185W (70–76% FTP)",
                    "• 15' los • 3×10' exact op Knokke-Heist race-wattage in aero (4' los) • 8' los",
                    "Houdt spierspanning scherp met nul vermoeidheid.",
                    "- 15m 55-62%\n\n3x\n- 10m 70-76%\n- 4m 54%\n\n- 8m 50%", is_key=True, carbs_g_hr=75),
                _run_session(w, 2, r_d1, "easy", 4),
                _make_session(w, 2, "swim", "Woensdag Zwem Scherp — 2.000m", 40, 2.0, "1:53/100m",
                    "• 400m los • 8×150m op race-pace (20s rust) • 400m los", "Snel en ontspannen.", "- 2000m 98% Pace"),
                _run_session(w, 3, r_long, "long", 4),
                _make_session(w, 4, "swim", "Vrijdag Zwem Soepel — 1.800m", 36, 1.8, "1:55/100m • Easy",
                    "• 400m los • 5×200m steady (25s rust) • 400m pullbuoy los", "3× zwem blijft hoog in frequentie maar kort!", "- 1800m 95% Pace"),
                _make_session(w, 5, "bike", "Zaterdag Losrijden (45')", 45, 22.0, "135–155W • Z1–Z2",
                    "• 45' soepel draaien + 3×2' race-wattage.", "Geen vermoeidheid maken.", "- 45m 58-66%"),
                _make_session(w, 6, "bike", "Laatste Taper-Rit (110') + 20' Mini-Brick", 110, 55.0, "160–175W • Race-gevoel",
                    "• 1u50 lekker in aero (laatste materiaalcheck: banden, remmen, 4iiii batterij, bidonhouders!) + 20' loslopen.",
                    "Exact 1 week voor Knokke-Heist — alles voelt licht en gecontroleerd!",
                    "- 20m 55-62%\n\n2x\n- 25m 70-74%\n- 10m 58%\n\n- 20m 55%", is_key=True, carbs_g_hr=80),
                _run_session(w, 6, r_brick, "brick", 4),
            ]
        elif w == 37:
            sessions += [
                _make_session(w, 0, "swim", "Race Week Zwem 1 — 1.800m", 36, 1.8, "1:55/100m • Easy",
                    "• 400m los • 6×150m op race-ritme (25s rust) • 500m los",
                    "Soepel blijven.", "- 1800m 94% Pace"),
                _make_session(w, 1, "bike", "Race Week Fiets Activatie (50')", 50, 25.0, "150–175W • Scherp",
                    "• 15' los • 3×5' op race-wattage in aero (3' los) • 11' los",
                    "Houdt spierspanning exact goed.", "- 15m 55-62%\n\n3x\n- 5m 70-75%\n- 3m 54%\n\n- 11m 50%"),
                _run_session(w, 2, 25, "race_act", 4),
                _make_session(w, 3, "rest", "Rustdag • Materiaal & T1/T2 Tassen Pakken", 0, 0.0, "Herstel & Logistiek",
                    "• Volledige rust. Check: Giant Propel, 2 reservebandjes/CO2 (les van 5 sept 2026!), wetsuit, gels, zout, Garmin opgeladen.",
                    "Rustig hoofd = sterke race.", ""),
                _make_session(w, 4, "swim", "Race Week Zwem 2: Damse Vaart Loszwem (22') + Carb-Loading", 22, 1.0, "Easy • Wetsuit",
                    "• 20' ontspannen zwemmen (wetsuitcheck!) + start Carb-Loading (8–10g carbs/kg = ~650–750g carbs vandaag!).",
                    "2e zwem in Race Week! Weinig vezels/vet, veel rijst/pasta/wit brood/sportdrank.", "- 1000m 85% Pace"),
                _make_session(w, 5, "bike", "Bike Check-in Knokke-Heist + 20' Shakeout", 25, 10.0, "Z1 • Check-in",
                    "• 15–20' losfietsen + 10' loslopen (ochtend) • Fiets & tassen inchecken • Carb-loading dag 2 • Vroeg slapen!",
                    "Je werk is gedaan. Vertrouw op je 37 weken voorbereiding!", "- 25m 55-62%"),
                _make_session(w, 6, "race", "RACE DAY: IRONMAN Belgium Knokke-Heist! 🏆", 695, 226.3,
                    "A-Doel: Sub-12u • B-Doel: Sterk & Gezond Finishen!",
                    "• ZWEM (3,8 km Damse Vaart): Rustig starten, 1:55–2:00/100m (~1:14–1:16), ademhaling onder controle.\n"
                    "• FIETS (180 km Polders): 68–72% FTP in aero (~5:25–5:40), NOOIT > 82% FTP tegen de wind! 75–85g carbs/u + elektrolyten vanaf minuut 10.\n"
                    "• LOOP (42,2 km Zeedijk): Eerste 10 km bewust inhouden (HR < 150, cadans 178+, spoorrails!), elke drinkpost water/cola/gel (of slimme 9'/1' strategie). GENIET VAN DE FINISH OP HET STRAND!",
                    "Je hebt hier 37 weken wetenschappelijk en gedisciplineerd naartoe gewerkt. Race je eigen plan, eet op tijd en word een IRONMAN!",
                    "", is_key=True, knee_flag=True, carbs_g_hr=80),
            ]

    return sessions


def init_db(reset_plan=False):
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=DELETE;")
    conn.row_factory = sqlite3.Row

    conn.executescript("""
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS weeks (
            week_num INTEGER PRIMARY KEY, start_date TEXT, end_date TEXT, phase TEXT,
            phase_color TEXT, title TEXT, focus TEXT, target_hours REAL, r2r_stage INTEGER,
            carbs_g_hr INTEGER, is_recovery INTEGER, is_exam INTEGER, is_vacation INTEGER
        );
        CREATE TABLE IF NOT EXISTS workouts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, external_id TEXT UNIQUE, week_num INTEGER,
            date TEXT, day_of_week INTEGER, discipline TEXT, title TEXT, duration_min INTEGER,
            distance_km REAL, zone_target TEXT, blocks TEXT, coaching_note TEXT, intervals_desc TEXT,
            is_key INTEGER DEFAULT 0, knee_flag INTEGER DEFAULT 0, carbs_g_hr INTEGER DEFAULT 0,
            status TEXT DEFAULT 'planned', actual_duration_min INTEGER, actual_distance_km REAL,
            rpe INTEGER, knee_pain INTEGER, session_notes TEXT, intervals_event_id TEXT
        );
        CREATE TABLE IF NOT EXISTS checkins (
            date TEXT PRIMARY KEY, rpe INTEGER, feel INTEGER, knee_pain_during INTEGER,
            knee_pain_24h INTEGER, sleep_feel INTEGER, exam_stress INTEGER, notes TEXT, updated_at TEXT,
            workout_id INTEGER
        );
        CREATE TABLE IF NOT EXISTS activities (
            id TEXT PRIMARY KEY, source TEXT, date TEXT, start_time TEXT, discipline TEXT,
            raw_type TEXT, name TEXT, duration_min REAL, distance_km REAL, avg_hr REAL,
            max_hr REAL, avg_watts REAL, np_watts REAL, training_load REAL, pace_str TEXT,
            strength_type TEXT DEFAULT '', manual_discipline INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS wellness (
            date TEXT PRIMARY KEY, source TEXT, hrv REAL, resting_hr REAL, sleep_secs REAL,
            sleep_score REAL, body_battery_max REAL, body_battery_min REAL, stress REAL,
            ctl REAL, atl REAL, tsb REAL, ramp_rate REAL, weight REAL, raw_json TEXT
        );
        CREATE TABLE IF NOT EXISTS rehab_progress (id TEXT PRIMARY KEY, data_json TEXT, updated_at TEXT);
        CREATE TABLE IF NOT EXISTS coach_undo_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, summary TEXT,
            snapshot_json TEXT, undone INTEGER DEFAULT 0
        );
    """)

    defaults = {
        "athlete_name": "Axel Sledz", "race_name": "IRONMAN Belgium Knokke-Heist", "race_date": "2027-09-05",
        "goal_a": "Sub-12:00:00", "goal_b": "Gezond & sterk finishen", "weight_kg": "80", "height_cm": "189.5",
        "hr_max": "204", "rhr_baseline": "50", "lt1_hr": "138", "lt2_hr": "189", "bike_ftp": "230",
        "swim_css_sec": "116", "run_easy_pace_sec": "365", "r2r_current_stage": "0",
        "intervals_athlete_id": "i857384", "intervals_api_key": "", "intervals_last_sync": "",
        "gemini_api_key": "", "pool_length_m": "25",
    }
    for k, v in defaults.items():
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))

    existing_w = conn.execute("SELECT COUNT(*) FROM weeks").fetchone()[0]
    if existing_w == 0 or reset_plan:
        conn.execute("DELETE FROM weeks")
        for meta in WEEKS_META:
            w, phase, color, title, focus, hrs, r2r, carbs, rec, ex, vac = meta
            s_dt = START_MONDAY + timedelta(days=(w - 1) * 7)
            e_dt = s_dt + timedelta(days=6)
            conn.execute(
                """INSERT INTO weeks (week_num, start_date, end_date, phase, phase_color, title, focus,
                   target_hours, r2r_stage, carbs_g_hr, is_recovery, is_exam, is_vacation)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (w, s_dt.isoformat(), e_dt.isoformat(), phase, color, title, focus, hrs, r2r, carbs,
                 int(rec), int(ex), int(vac))
            )

    existing_wo = conn.execute("SELECT COUNT(*) FROM workouts").fetchone()[0]
    if existing_wo == 0 or reset_plan:
        if reset_plan:
            conn.execute("DELETE FROM workouts")
        sessions = generate_all_workouts()
        for s in sessions:
            conn.execute(
                """INSERT OR IGNORE INTO workouts
                   (external_id, week_num, date, day_of_week, discipline, title, duration_min,
                    distance_km, zone_target, blocks, coaching_note, intervals_desc,
                    is_key, knee_flag, carbs_g_hr, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (s["external_id"], s["week_num"], s["date"], s["day_of_week"], s["discipline"],
                 s["title"], s["duration_min"], s["distance_km"], s["zone_target"], s["blocks"],
                 s["coaching_note"], s["intervals_desc"], s["is_key"], s["knee_flag"],
                 s["carbs_g_hr"], s["status"])
            )
        acts = conn.execute(
            "SELECT date, discipline, duration_min, distance_km FROM activities WHERE date >= ? ORDER BY date, start_time",
            (START_MONDAY.isoformat(),)
        ).fetchall()
        for a in acts:
            match = conn.execute(
                "SELECT id FROM workouts WHERE date=? AND discipline=? AND status='planned' ORDER BY id LIMIT 1",
                (a["date"], a["discipline"])
            ).fetchone()
            if match:
                conn.execute(
                    "UPDATE workouts SET status='completed', actual_duration_min=?, actual_distance_km=? WHERE id=?",
                    (int(round(a["duration_min"] or 0)), round(a["distance_km"] or 0, 2), match["id"])
                )

    default_rehab = {
        "stage": 0,
        "gates": {
            "s0_kine_ok": False, "s0_daily_pain_low": False, "s0_stepdown_clean": False, "s0_hop_test_clean": False,
            "s1_three_sessions_ok": False, "s1_no_24h_spike": False,
            "s2_30min_continuous": False, "s2_cadence_176": False,
            "s3_90min_clean": False, "s3_brick_30min": False,
        },
        "bikefit_checks": {
            "bf_saddle_height": False, "bf_cleat_float": False, "bf_q_factor": False,
            "bf_aerobar_reach": False, "bf_crank_length_4iiii": False,
        },
    }
    conn.execute(
        "INSERT OR IGNORE INTO rehab_progress (id, data_json, updated_at) VALUES (?, ?, ?)",
        ("main", json.dumps(default_rehab), datetime.now().isoformat())
    )

    existing_act = conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0]
    if existing_act == 0 and os.path.exists(CSV_PATH):
        import_strava_csv(conn, CSV_PATH)

    conn.commit()
    conn.close()
    return DB_PATH


def import_strava_csv(conn, csv_path):
    count = 0
    with open(csv_path, encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        headers = next(reader)
        idx_map = {}
        for i, h in enumerate(headers):
            idx_map.setdefault(h, []).append(i)

        def gv(row, col, pick=0):
            idxs = idx_map.get(col, [])
            return row[idxs[pick]] if len(idxs) > pick else ""

        for r in reader:
            ds = gv(r, "Activity Date")
            try:
                dt = datetime.strptime(ds, "%b %d, %Y, %I:%M:%S %p")
            except Exception:
                continue
            if dt < datetime(2025, 12, 1):
                continue

            raw_type = gv(r, "Activity Type")
            if raw_type in ("Ride", "Virtual Ride", "E-Bike Ride"):
                disc = "bike"
            elif raw_type == "Swim":
                disc = "swim"
            elif raw_type == "Run":
                disc = "run"
            elif raw_type in ("Weight Training", "Workout"):
                disc = "strength"
            else:
                disc = "other"

            moving_s = float(gv(r, "Moving Time") or 0)
            dist_m = float(gv(r, "Distance", 1) or 0)
            avg_hr = float(gv(r, "Average Heart Rate") or 0) or None
            max_hr = float(gv(r, "Max Heart Rate", 1) or gv(r, "Max Heart Rate", 0) or 0) or None
            avg_w = float(gv(r, "Average Watts") or 0) or None
            np_w = float(gv(r, "Weighted Average Power") or 0) or None
            rel_eff = float(gv(r, "Relative Effort", 1) or gv(r, "Relative Effort", 0) or 0) or None

            pace_str = ""
            if disc == "swim" and dist_m > 0 and moving_s > 0:
                s100 = moving_s / (dist_m / 100.0)
                pace_str = f"{int(s100//60)}:{int(s100%60):02d}/100m"
            elif disc == "run" and dist_m > 0 and moving_s > 0:
                skm = moving_s / (dist_m / 1000.0)
                pace_str = f"{int(skm//60)}:{int(skm%60):02d}/km"
            elif disc == "bike" and moving_s > 0 and dist_m > 0:
                pace_str = f"{(dist_m/1000.0)/(moving_s/3600.0):.1f} km/u"

            act_id = f"csv_{gv(r, 'Activity ID')}"
            conn.execute(
                """INSERT OR IGNORE INTO activities
                   (id, source, date, start_time, discipline, raw_type, name, duration_min,
                    distance_km, avg_hr, max_hr, avg_watts, np_watts, training_load, pace_str)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (act_id, "csv_export", dt.strftime("%Y-%m-%d"), dt.isoformat(), disc, raw_type,
                 gv(r, "Activity Name"), round(moving_s / 60.0, 1), round(dist_m / 1000.0, 2),
                 avg_hr, max_hr, avg_w, np_w, rel_eff, pace_str)
            )
            count += 1
    return count


if __name__ == "__main__":
    init_db(reset_plan=True)
    print("Pro-geoptimaliseerd 37-weken trainingsplan succesvol ingeladen!")
