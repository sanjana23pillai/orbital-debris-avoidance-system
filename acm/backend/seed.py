"""
Startup data generator for the ACM simulation.
Generates 55 satellites in realistic LEO orbits, 10,000 debris objects,
and 5 deliberate close-approach scenarios for conjunction detection testing.
"""
import numpy as np
from datetime import datetime, timezone

from backend.config import MU, RE, INIT_FUEL
from backend.physics.kepler import keplerian_to_state
from backend.state_store import StateStore, Satellite


# Initial simulation epoch: 2026-03-12T08:00:00.000Z
SEED_EPOCH = datetime(2026, 3, 12, 8, 0, 0, tzinfo=timezone.utc)
SEED_EPOCH_UNIX = SEED_EPOCH.timestamp()


def seed_satellites(store: StateStore) -> None:
    """Generate 55 satellites across 11 orbital planes."""
    np.random.seed(42)

    n_planes = 11
    sats_per_plane = 5
    altitudes = np.linspace(400, 800, n_planes)           # km
    inclinations_deg = np.linspace(45, 98, n_planes)       # degrees

    sat_index = 1
    for plane in range(n_planes):
        alt = altitudes[plane]
        inc = np.radians(inclinations_deg[plane])
        raan = np.radians(plane * (360.0 / n_planes))     # evenly spaced RAANs
        a = RE + alt
        e = 0.001  # near-circular

        for slot in range(sats_per_plane):
            nu = np.radians(slot * (360.0 / sats_per_plane))  # spread in true anomaly
            argp = 0.0

            state = keplerian_to_state(a, e, inc, raan, argp, nu)
            sat_id = f"SAT-Alpha-{sat_index:02d}"

            # Randomize fuel slightly (40-50 kg)
            fuel = INIT_FUEL - np.random.uniform(0, 10)

            store.satellites[sat_id] = Satellite(
                id=sat_id,
                state=state,
                fuel_kg=fuel,
                nominal_slot=state.copy(),
            )
            sat_index += 1


def seed_debris(store: StateStore) -> None:
    """Generate 10,000 debris objects in random LEO orbits (300-1200 km)."""
    np.random.seed(123)
    n_debris = 10000

    # Random orbital elements
    altitudes = np.random.uniform(300, 1200, n_debris)     # km
    inclinations = np.random.uniform(0, 180, n_debris)     # degrees -> radians
    raans = np.random.uniform(0, 360, n_debris)            # degrees -> radians
    argps = np.random.uniform(0, 360, n_debris)            # degrees -> radians
    nus = np.random.uniform(0, 360, n_debris)              # degrees -> radians
    eccs = np.random.uniform(0, 0.05, n_debris)            # near-circular

    states = np.zeros((n_debris, 6))
    ids = []

    for i in range(n_debris):
        a = RE + altitudes[i]
        e = eccs[i]
        inc = np.radians(inclinations[i])
        raan = np.radians(raans[i])
        argp = np.radians(argps[i])
        nu = np.radians(nus[i])

        states[i] = keplerian_to_state(a, e, inc, raan, argp, nu)
        ids.append(f"DEB-{i + 1:05d}")

    store.debris_states = states
    store.debris_ids = ids


def seed_close_approaches(store: StateStore) -> None:
    """
    Create 5 debris objects on near-collision trajectories with specific satellites.
    Strategy: place debris at the satellite's current position offset by a small
    amount, with a slightly different velocity so they converge over time.
    The satellite and debris are co-located now and will naturally drift apart
    then re-approach due to differential orbital mechanics.

    Simpler approach: place debris very close to the satellite with a small
    relative velocity offset. The KD-tree will pick these up immediately.
    """
    from backend.physics.kepler import state_to_keplerian, keplerian_to_state

    target_sats = ["SAT-Alpha-03", "SAT-Alpha-12", "SAT-Alpha-25",
                   "SAT-Alpha-38", "SAT-Alpha-50"]
    # Small offsets in km — these create objects that are currently within
    # the warning zone or will drift into it
    offsets_km = [2.0, 4.0, 0.08, 3.5, 1.5]

    for idx, (sat_id, offset_km) in enumerate(zip(target_sats, offsets_km)):
        sat = store.satellites.get(sat_id)
        if sat is None:
            continue

        # Get satellite orbital elements and create debris in a similar orbit
        # but offset in true anomaly so they approach
        kep = state_to_keplerian(sat.state)

        # Strategy: same orbit but offset true anomaly by a tiny amount
        # and slightly different semi-major axis to create drift
        deb_a = kep['a'] + np.random.uniform(-0.5, 0.5)  # +/- 500m SMA
        deb_nu = kep['nu'] + offset_km / kep['a']  # offset in true anomaly

        deb_state = keplerian_to_state(
            deb_a, kep['e'], kep['i'],
            kep['raan'], kep['argp'], deb_nu
        )

        # Additionally, add a small cross-track velocity to create approach geometry
        r_hat = sat.state[:3] / np.linalg.norm(sat.state[:3])
        deb_state[3:] += r_hat * np.random.uniform(-0.0005, 0.0005)

        # Overwrite debris slots
        store.debris_states[idx] = deb_state

    # Also seed some debris that are within ~10-40 km of satellites right now
    # (these will be picked up by the KD-tree even in a short horizon scan)
    extra_targets = ["SAT-Alpha-07", "SAT-Alpha-15", "SAT-Alpha-30",
                     "SAT-Alpha-42", "SAT-Alpha-55"]
    for idx2, sat_id in enumerate(extra_targets):
        sat = store.satellites.get(sat_id)
        if sat is None:
            continue
        # Place debris ~15-30 km from satellite, closing slowly
        r_vec = sat.state[:3]
        v_vec = sat.state[3:]
        v_hat = v_vec / np.linalg.norm(v_vec)
        perp = np.cross(v_hat, np.array([0, 0, 1]))
        norm = np.linalg.norm(perp)
        if norm < 0.01:
            perp = np.cross(v_hat, np.array([0, 1, 0]))
            norm = np.linalg.norm(perp)
        perp = perp / norm

        dist = np.random.uniform(15, 30)
        closing_speed = np.random.uniform(0.001, 0.003)  # 1-3 m/s closing

        deb_pos = r_vec + dist * perp
        r_mag = np.linalg.norm(deb_pos)
        v_circ = np.sqrt(MU / r_mag)
        # Give it orbital velocity + slight closing component
        deb_vel = np.cross(np.array([0, 0, 1]), deb_pos)
        deb_vel = deb_vel / np.linalg.norm(deb_vel) * v_circ
        deb_vel -= perp * closing_speed

        deb_state = np.concatenate([deb_pos, deb_vel])
        slot = 5 + idx2  # slots 5-9
        store.debris_states[slot] = deb_state


def seed_data(store: StateStore) -> None:
    """
    Full seed: generate all objects and set initial simulation time.
    Called during FastAPI startup.
    """
    store.reset(last_action="seed")
    store.sim_start_time = SEED_EPOCH_UNIX
    store.sim_time = SEED_EPOCH_UNIX

    seed_satellites(store)
    print(f"[SEED] Generated {len(store.satellites)} satellites")

    seed_debris(store)
    print(f"[SEED] Generated {len(store.debris_ids)} debris objects")

    seed_close_approaches(store)
    print("[SEED] Placed 5 close-approach debris objects")

    print(f"[SEED] Simulation epoch: {SEED_EPOCH.isoformat()}")
