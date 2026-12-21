#!/bin/bash
cd "$(dirname "$0")"
echo "🚀 IRONMAN Knokke-Heist 2027 Training Hub starten..."
(sleep 1.5 && open "http://localhost:8765") &
python3 server.py
