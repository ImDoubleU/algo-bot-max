"""Coverage for the preserved rescue mission and the new height-based arcade."""

# ruff: noqa: E501 -- embedded JavaScript replay traces.
import json

import pytest

from app.services import arcade_runtime
from app.services.arcade import GAMES, RETIRED_GAMES, ArcadeError
from tests.test_arcade_server import store as store
from tests.test_arcade_server import trace

STEER_TO_NEXT = """
  const climb = w.summit;
  function steer(direction) {
    if (direction !== climb.direction) send({type:'summit_move', direction});
  }
  function follow() {
    const pad = climb.platforms.find(p => p.index > climb.lastLanded
      && p.kind !== 'phase' && !p.broken && p.y > climb.camera - 70);
    if (!pad) return;
    const x = ArcadeSummit.platformX(pad, w.time);
    const shift = (x - climb.x + 540) % 360 - 180;
    steer(Math.abs(shift) < 12 ? 0 : Math.sign(shift));
  }
"""


@pytest.mark.parametrize("game", RETIRED_GAMES)
def test_retired_games_disappear_from_catalogue_sessions_and_boards(store, game):
    assert game not in GAMES
    assert game not in {item["id"] for item in arcade_runtime.catalogue()}
    assert game not in store.profile("p1")["journeys"]
    with pytest.raises(ArcadeError):
        store.session("p1", game, "ranked", "touch")
    with pytest.raises(ArcadeError):
        store.board(game)


def test_both_control_schemes_share_a_ranked_course_and_replayed_score(store):
    session = store.session("p1", "summit", "ranked", "keyboard")
    touch = store.session("p2", "summit", "ranked", "touch")
    assert session["setup"]["seed"] == touch["setup"]["seed"]
    assert session["setup"]["summitRules"] == touch["setup"]["summitRules"] == 2
    result = trace(
        session["setup"],
        STEER_TO_NEXT
        + """
      while (w.score < 135 && !w.ended && w.tick < 1800) { follow(); W.advance(w, 1); }
      steer(1);
      while (!w.ended && w.tick < 4200) W.advance(w, 1);
    """,
    )
    assert result["report"]["complete"]
    assert result["report"]["score"] >= GAMES["summit"][0]
    assert result["report"]["details"]["landings"] > 0
    assert result["report"]["details"]["pickups"] > 0
    assert (
        arcade_runtime.verify(session["setup"], result["events"], result["ticks"])
        == result["report"]
    )
    store.clock_action("p1", session["id"], "start")
    store.clock.advance(result["ticks"] / 60 + 1)
    saved = store.finish("p1", session["id"], result["events"], result["ticks"])
    assert saved["run"]["accepted"]
    assert store.profile("p1")["best"]["summit"] == result["report"]["score"]
    assert store.board("summit")["rows"][0]["player"] == "p1"


@pytest.mark.parametrize("stage", [1, 4, 8, 12, 16, 20, 24])
def test_summit_journey_chapters_have_reachable_routes(stage):
    setup = {
        "game": "summit",
        "seed": 32 + stage,
        "mode": "journey",
        "clockRules": 2,
        "summitRules": 2,
        "journey": {"stage": stage},
    }
    result = trace(
        setup,
        STEER_TO_NEXT
        + """
      while (!w.ended && w.tick < 8000) { follow(); W.advance(w, 1); }
    """,
    )
    assert result["report"]["journey"]["success"], result["report"]


def test_summit_invalid_actions_cannot_add_points_and_peak_never_decreases():
    with arcade_runtime.context() as vm:
        data = json.loads(
            vm.eval("""(() => {
          const W = ArcadeWorld, w = W.create({game:'summit', seed:4, clockRules:2});
          const invalid = W.input(w, {type:'summit_move', direction:99, score:10000});
          W.advance(w,350); const idle=w.score;
          W.input(w,{type:'summit_move',direction:1});W.advance(w,37);
          const reached=w.score;
          W.input(w,{type:'summit_move',direction:0});W.advance(w,180);
          return JSON.stringify({invalid,idle,reached,best:w.score,clock:ArcadeClock.view(w).kind});
        })()""")
        )
    assert data["invalid"] is False
    assert data["idle"] == 0
    assert 0 < data["reached"] <= data["best"]
    assert data["clock"] == "elapsed"


def test_rescue_requires_adjacent_movement_and_returning_with_cargo():
    with arcade_runtime.context() as vm:
        data = json.loads(
            vm.eval("""(()=>{
          const W=ArcadeWorld,w=W.create({game:'evolve',evolveRules:3,seed:4,clockRules:2});
          const f=w.frontier;f.map[24]={kind:'beast',level:8};
          const teleport=W.input(w,{type:'cell',i:0});
          W.input(w,{type:'cell',i:24});const unbanked=w.score;
          W.advance(w,12);W.input(w,{type:'cell',i:30});
          return JSON.stringify({teleport,unbanked,score:w.score,saved:f.saved,team:f.team,cargo:f.cargo});})()""")
        )
    assert data == dict(teleport=False, unbanked=0, score=96, saved=1, team=[8], cargo=[])


def test_legacy_evolution_replays_keep_the_old_grid():
    with arcade_runtime.context() as vm:
        assert vm.eval("!!ArcadeWorld.create({game:'evolve',seed:1,evolveRules:2}).expedition")
        assert vm.eval("!ArcadeWorld.create({game:'evolve',seed:1,evolveRules:2}).frontier")
