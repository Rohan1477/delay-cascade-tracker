from pipeline.cascades import find_cascades


def day(*delays, chains=None, swap_before=None):
    """One aircraft's day from (dep_delay, arr_delay) pairs, all in chain 1 unless told otherwise."""
    chains = chains or [1] * len(delays)
    return [
        {"flight_id": number, "chain_id": chain, "flight_date": "2026-09-03", "tail": "N1",
         "dep_delay": dep, "arr_delay": arr, "possible_swap": number == swap_before}
        for number, ((dep, arr), chain) in enumerate(zip(delays, chains), start=1)
    ]


def found(flights):
    """(root, last, legs, minutes) for each cascade."""
    return [(c["root_flight_id"], c["last_flight_id"], c["downstream_legs"],
             c["downstream_delay_min"]) for c in find_cascades(flights)]


def test_exactly_15_minutes_is_late():
    assert found(day((15, 0), (15, 0), (15, 0))) == [(1, 3, 2, 30)]


def test_14_minutes_is_not_late():
    assert found(day((14, 14), (15, 0), (15, 0))) == []  # leg 1 is no root, so only 1 downstream
    assert found(day((15, 0), (15, 0), (14, 0))) == []


def test_root_that_is_late_only_on_arrival():
    assert found(day((0, 40), (35, 30), (20, 18))) == [(1, 3, 2, 55)]


def test_downstream_legs_must_depart_late_not_just_arrive_late():
    assert found(day((20, 20), (20, 20), (0, 60))) == []


def test_too_few_downstream_legs():
    assert found(day((30, 30), (30, 30))) == []


def test_chain_break_stops_the_run():
    late = (30, 30)
    assert found(day(late, late, late, late, chains=[1, 1, 2, 2])) == []
    assert found(day(late, late, late, late, chains=[1, 1, 1, 2])) == [(1, 3, 2, 60)]


def test_possible_swap_stops_the_run():
    late = (30, 30)
    assert found(day(late, late, late, swap_before=3)) == []
    assert found(day(late, late, late, late, swap_before=4)) == [(1, 3, 2, 60)]


def test_leg_after_a_possible_swap_can_be_a_root():
    late = (30, 30)
    assert found(day(late, late, late, late, swap_before=2)) == [(2, 4, 2, 60)]


def test_two_separate_cascades_in_one_day():
    flights = day((20, 20), (20, 20), (20, 20), (0, 0), (0, 30), (40, 0), (50, 0))
    assert found(flights) == [(1, 3, 2, 40), (5, 7, 2, 90)]


def test_leg_that_ends_one_run_can_start_the_next():
    # Leg 4 leaves on time, which ends the first run, but arrives late and starts the second.
    flights = day((20, 20), (20, 20), (20, 5), (0, 30), (25, 0), (25, 0))
    assert found(flights) == [(1, 3, 2, 40), (4, 6, 2, 50)]
