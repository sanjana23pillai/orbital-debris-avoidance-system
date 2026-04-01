# ACM
## Autonomous Constellation Manager for NSH 2026

ACM is a judge-facing orbital debris avoidance and constellation management system built for the National Space Hackathon 2026 problem statement. It combines a physics-grounded backend with an executive mission-control frontend so judges can understand scale, threats, autonomy, and technical proof within seconds.

### What ACM shows immediately
- `55` managed satellites and `10,000+` tracked debris objects
- Predictive conjunction assessment with critical and warning CDMs
- Autonomous evasion, recovery, blackout handling, and graveyard logic
- A mission story ribbon, outcome band, map, globe, threat table, and maneuver timeline
- Benchmark and validation panels tied directly to the problem statement

### Judge flow
1. Open `http://localhost:8000`
2. Use a preset:
   - `Critical Conjunction`
   - `Blackout / No LOS`
   - `Recovery to Slot`
   - `Low Fuel / Graveyard`
3. Watch the story ribbon, outcome band, threat panel, and timeline update together
4. Run `Benchmarks` for deterministic technical proof

### Run
```powershell
cd <repo-root>\acm
.venv\Scripts\Activate.ps1
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

Open:
- App: `http://localhost:8000`
- API docs: `http://localhost:8000/docs`

### Core interfaces
- Required:
  - `POST /api/telemetry`
  - `POST /api/maneuver/schedule`
  - `POST /api/simulate/step`
- Additive judge helpers:
  - `GET /api/visualization/snapshot`
  - `GET /api/cdm/active`
  - `GET /api/satellite/{id}/detail`
  - `GET /api/metrics`
  - `GET /api/metrics/benchmark`
  - `POST /api/simulate/control`
  - `POST /api/demo/reset`
  - `POST /api/demo/preset/{preset_name}`

### Submission docs
- [TECHNICAL_REPORT.md](./TECHNICAL_REPORT.md)
- [DEMO_VIDEO_SCRIPT.md](./DEMO_VIDEO_SCRIPT.md)
- [DEVELOPER_GUIDE.md](./DEVELOPER_GUIDE.md)
- [BACKEND_VERIFICATION_REPORT.md](./BACKEND_VERIFICATION_REPORT.md)
