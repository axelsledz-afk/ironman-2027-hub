# IRONMAN Belgium Knokke-Heist 2027 — Axel's Training Hub

Persoonlijke dark-mode trainingsapp (37-weken schema, RPE/kniepijn check-in, Knie & Rehab protocol, Knokke-Heist Simulator & Voeding, Coach Chatbot en live Intervals.icu / Garmin Connect API-koppeling).

## 1. Lokaal draaien op Mac
Dubbelklik op `Start_IRONMAN_App.command` of run:
```bash
python3 server.py
```
Open daarna http://localhost:8765 (of op iPhone via zelfde Wi-Fi: http://Laptop-van-Axel.local:8765).

## 2. Privé online zetten via Private GitHub Repo (24/7 op gsm & laptop)
> **Let op:** GitHub zelf (GitHub Pages) ondersteunt enkel statische HTML zonder Python-server, database of wachtwoordbeveiliging. Koppel deze **Private GitHub-repository** daarom aan een kleine Docker-host met persistente opslag (zoals **Railway**, **Render** of **Fly.io**).

Stel bij je host de volgende **Environment Variables** in (nooit in GitHub zetten!):
- `IRONMAN_PASSWORD` = jouw geheime inlogwachtwoord (activeert automatisch het privé-inlogscherm zodat enkel jij erin kan!)
- `IRONMAN_SESSION_SECRET` = een lange willekeurige tekst (zodat je op je iPhone 30 dagen ingelogd blijft)
- `IRONMAN_DB_PATH` = `/data/ironman.db` (koppel een **Persistent Volume** gemount op `/data` zodat je check-ins & schema blijvend bewaard worden!)
- `INTERVALS_ATHLETE_ID` = `i857384`
- `INTERVALS_API_KEY` = jouw Intervals.icu API-key

De `Dockerfile` in deze map werkt direct op Railway, Render en Fly.io zonder extra configuratie.
