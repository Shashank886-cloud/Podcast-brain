"""One shared Podcast Brain (app/shared.py): three made-up computers and a made-up Google Drive folder. Shashank, 2026-12-31."""
import json
import shutil

import pytest
from PIL import Image

from test_carousels import ce, made, read, slide  # noqa: F401 - ce is the fixture


class Computer:
    """Podcast Brain on one computer: its own workspace, settings and shared-folder path."""

    def __init__(self, name, tmp, drive, monkeypatch):
        self.name, self.dir, self.drive, self.mp = name, tmp / name, drive, monkeypatch
        (self.dir / "ws" / "Podcast Brain").mkdir(parents=True)

    def __enter__(self):
        for k, v in {"PB_WORKSPACE": self.dir / "ws", "PB_SETTINGS": self.dir / "data" / "settings.json", "PB_TOOLS": self.dir / "data" / "tools.json"}.items():
            self.mp.setenv(k, str(v))
        return self

    def __exit__(self, *a):
        pass


@pytest.fixture()
def team(ce, tmp_path, monkeypatch):  # noqa: F811
    from app import carousels_setup, shared
    monkeypatch.setattr(shared, "start", lambda: None)
    monkeypatch.setenv("PB_SHARED_LOOK", "")
    drive = tmp_path / "drive" / shared.NAME
    drive.mkdir(parents=True)
    out = [Computer(n, tmp_path, drive, monkeypatch) for n in ("Shashank", "Sakshi", "Swaroop")]
    for c in out:
        with c:
            carousels_setup.allow()
            shared.connect(str(drive), c.name)
    return out


def sync(*computers, times=1):
    from app import shared
    for _ in range(times):
        for c in computers:
            with c:
                shared.look(always=True)


def page(c, ce):  # noqa: F811
    with c:
        return {x["title"]: x for g in ce.status()["guests"] for x in g["carousels"]}


def type_in(c, ce, cid, text, n=2):  # noqa: F811
    with c:
        ce.type_words(cid, n, lines=[{"text": text, "yellow": True}])


def everything(c, ce):  # noqa: F811
    """What the others should have too, pictures included."""
    from app import shared
    with c:
        st, out = ce.load(), {}
        for kind in ("sources", "carousels"):
            for x in st[kind]:
                files = {rel: shared._sha(ce.root() / "work" / x["id"] / rel) for rel in shared.KINDS[kind].files(x) if (ce.root() / "work" / x["id"] / rel).is_file()}
                out[x["id"]] = ({k: v for k, v in x.items() if k not in shared.LOCAL}, files)
        return out


def test_a_carousel_made_on_one_computer_can_be_edited_on_all_three(team, ce):  # noqa: F811
    a, b, c = team
    with a:
        cid = made(ce)["id"]
    sync(a, b, c)
    assert everything(a, ce) == everything(b, ce) == everything(c, ce)
    x = page(c, ce)["Invest first"]
    assert x["made_by"] == "Shashank" and x["status"] == "ready" and x["versions"][0]["by"] == "Shashank"
    with c:
        assert len(list((ce.saved_dir() / "Dr. X").rglob("Slide *.png"))) == 6
    type_in(b, ce, cid, "Sakshi changed this.")
    sync(b, a, c)
    for one in team:
        x = page(one, ce)["Invest first"]
        assert x["slides"][1]["lines"][0]["text"] == "Sakshi changed this." and [v["by"] for v in x["versions"]] == ["Shashank", "Sakshi"]
    assert everything(a, ce) == everything(b, ce) == everything(c, ce)


def test_nothing_is_written_twice_when_nothing_happens(team, ce):  # noqa: F811
    a, b, c = team
    with a:
        made(ce)
    sync(a, b, c, times=3)
    before = {p: p.stat().st_mtime_ns for p in a.drive.rglob("*") if p.is_file()}
    sync(a, b, c, times=2)
    assert before == {p: p.stat().st_mtime_ns for p in a.drive.rglob("*") if p.is_file()}


def test_two_people_change_the_same_carousel_offline_and_both_versions_stay(team, ce, monkeypatch):  # noqa: F811
    from app import clip_covers as cc
    a, b, c = team
    with a:
        cid = made(ce)["id"]
    sync(a, b, c)
    monkeypatch.setattr(cc, "now", lambda: "2027-01-01T10:00:00+05:30")
    type_in(a, ce, cid, "From Shashank.")
    monkeypatch.setattr(cc, "now", lambda: "2027-01-01T11:00:00+05:30")
    type_in(b, ce, cid, "From Sakshi.")
    sync(a, b, c, times=3)
    assert everything(a, ce) == everything(b, ce) == everything(c, ce)
    x = page(c, ce)["Invest first"]
    assert [(v["n"], v["by"]) for v in x["versions"]] == [(1, "Shashank"), (2, "Shashank"), (3, "Sakshi")] and x["shown"] == 3
    with c:
        ce.go_to(cid, 2)
        assert ce._shown(ce.get(cid))["slides"][1]["lines"][0]["text"] == "From Shashank."
        assert (ce._drawn(cid, 2) / "slide_2.png").read_bytes() != (ce._drawn(cid, 3) / "slide_2.png").read_bytes()


def test_all_three_change_it_at_once(team, ce):  # noqa: F811
    a, b, c = team
    with a:
        cid = made(ce)["id"]
    sync(a, b, c)
    for one in team:
        type_in(one, ce, cid, f"From {one.name}.")
    sync(a, b, c, times=4)
    assert everything(a, ce) == everything(b, ce) == everything(c, ce)
    assert sorted(v["by"] for v in page(a, ce)["Invest first"]["versions"]) == ["Sakshi", "Shashank", "Shashank", "Swaroop"]


def test_deleted_for_everybody_and_brought_back_for_everybody(team, ce):  # noqa: F811
    from app import shared
    a, b, c = team
    with a:
        cid = made(ce)["id"]
        sid = ce.get(cid)["source"]
    sync(a, b, c)
    was = everything(a, ce)
    with b:
        ce.remove(cid)
        ce.remove(sid)
    sync(b, a, c)
    for one in team:
        with one:
            assert not ce.load()["carousels"] and not ce.load()["sources"] and not (ce.root() / "work" / cid).exists()
    with c:
        assert [(x["what"], x["title"]) for x in shared.status()["deleted"]][:1] and {x["id"] for x in shared.status()["deleted"]} == {cid, sid}
        shared.bring_back("carousels", cid)              # the video it was made from comes back with it
    sync(c, a, b)
    assert everything(a, ce) == everything(b, ce) == everything(c, ce) == was


def test_a_change_wins_over_a_delete(team, ce):  # noqa: F811
    a, b, c = team
    with a:
        cid = made(ce)["id"]
    sync(a, b, c)
    with a:
        ce.remove(cid)
    type_in(b, ce, cid, "Still needed.")
    sync(a, b, c, times=3)
    assert all(page(x, ce)["Invest first"]["slides"][1]["lines"][0]["text"] == "Still needed." for x in team)


def test_a_video_deleted_by_one_stays_when_another_made_a_carousel_from_it(team, ce):  # noqa: F811
    from test_carousels import deck
    a, b, c = team
    with a:
        s = read(ce)
    sync(a, b, c)
    with a:
        ce.remove(s["id"])
    with b:
        ce.answers.append(deck())
        ce.make(s["id"], s["topics"][0]["id"], background=False)
    sync(a, b, c, times=4)
    assert all("Invest first" in page(x, ce) for x in team)
    assert everything(a, ce) == everything(b, ce) == everything(c, ce)


@pytest.mark.parametrize("harm", ["unreadable", "missing", "pictures"])
def test_a_damaged_computer_never_empties_the_others(team, ce, harm):  # noqa: F811
    a, b, c = team
    with a:
        cid = made(ce)["id"]
    sync(a, b, c)
    was = everything(a, ce)
    with b:
        if harm == "unreadable":
            (ce.root() / "carousels.json").write_text("{half a fi", encoding="utf-8")
        elif harm == "missing":
            (ce.root() / "carousels.json").unlink()
        else:
            shutil.rmtree(ce.root() / "work" / cid / "v1")
    sync(b, a, c, times=2)
    assert everything(a, ce) == everything(b, ce) == everything(c, ce) == was


def test_what_this_computer_had_seen_can_get_lost(team, ce):  # noqa: F811
    a, b, c = team
    with a:
        cid = made(ce)["id"]
    type_in(a, ce, cid, "Second.")
    sync(a, b, c)
    (a.dir / "data" / "shared-seen.json").unlink()
    type_in(a, ce, cid, "Third.")
    sync(a, b, c, times=2)
    assert all(page(x, ce)["Invest first"]["slides"][1]["lines"][0]["text"] == "Third." for x in team)


def test_half_arrived_files_wait(team, ce):  # noqa: F811
    from app import shared
    a, b, c = team
    with a:
        made(ce)
    sync(a)
    pics = [p for p in a.drive.rglob("*.png")]
    whole = pics[0].read_bytes()
    pics[0].write_bytes(whole[:100])
    sync(b)
    assert page(b, ce) == {}
    with b:
        assert shared.status()["waiting"]
    pics[0].write_bytes(whole)
    sync(b)
    assert "Invest first" in page(b, ce) and everything(a, ce) == everything(b, ce)


def test_work_going_on_is_left_alone(team, ce):  # noqa: F811
    a, b, c = team
    with a:
        cid = made(ce)["id"]
    sync(a, b, c)
    with b:
        ce._update(cid, status="working")
    type_in(a, ce, cid, "New.")
    sync(a, b)
    with b:
        assert len(ce.get(cid)["versions"]) == 1 and ce.get(cid)["status"] == "working"
        ce._update(cid, status="ready")
    sync(b)
    assert page(b, ce)["Invest first"]["slides"][1]["lines"][0]["text"] == "New."


def test_the_drive_folder_gone_changes_nothing_here(team, ce, tmp_path):  # noqa: F811
    from app import shared
    a, *_ = team
    with a:
        made(ce)
        sync(a)
        a.drive.rename(tmp_path / "away")
        shared.safely(always=True)
        assert "Open Google Drive" in shared.status()["problem"] and not a.drive.exists() and "Invest first" in page(a, ce)
        (tmp_path / "away").rename(a.drive)
        shared.safely(always=True)
        assert shared.status()["problem"] == ""


def test_sign_ins_keys_and_videos_never_get_there(team, ce):  # noqa: F811
    a, b, c = team
    with a:
        cid = made(ce)["id"]
        for p in ("work/YouTube window/Default/Cookies", f"work/{cid}/secret.txt", f"work/{ce.get(cid)['source']}/video.mp4", "work/YouTube window/x.jpg"):
            f = ce.root() / p
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("PRIVATE")
        (a.dir / "data" / "tools.json").write_text('{"key": "PRIVATE"}')
    sync(a, b, c)
    assert not [p for p in a.drive.rglob("*") if p.is_file() and b"PRIVATE" in p.read_bytes()]
    assert {p.suffix for p in a.drive.rglob("*") if p.is_file()} <= {".json", ".png", ".jpg"}


def test_a_record_cannot_write_outside_its_folder(team, ce):  # noqa: F811
    a, b, _ = team
    with a:
        cid = made(ce)["id"]
    sync(a)
    p = next(a.drive.glob("computers/*/records-carousels.json"))
    d = json.loads(p.read_text())
    r = d["records"][cid]
    r["files"]["../../../../evil.png"] = next(iter(r["files"].values()))
    p.write_text(json.dumps(d))
    sync(b)
    assert not list(b.dir.rglob("evil.png")) and page(b, ce) == {}


def test_the_guest_named_by_one_is_named_for_all(team, ce):  # noqa: F811
    a, b, c = team
    with a:
        sid = ce.get(made(ce)["id"])["source"]
    sync(a, b, c)
    with b:
        ce.set_guest(sid, "Dr. Y")
    sync(b, a, c)
    for one in team:
        with one:
            assert [g["name"] for g in ce.status()["guests"]] == ["Dr. Y"] and (ce.saved_dir() / "Dr. Y").is_dir() and not (ce.saved_dir() / "Dr. X").exists()


# ------------------------------------------------------------------ what was learned

def texts(c, b=None):
    from app import clip_covers_learning as le
    with c:
        return {p["text"]: p for p in le.load(b)["preferences"]}


def test_learning_is_joined_and_a_wrong_one_goes_everywhere_for_good(team, ce):  # noqa: F811
    from app import clip_covers_learning as le
    a, b, c = team
    with a:
        le.add("Prefer questions")
        le.add("Avoid the word secret", b=ce.book())
    with b:
        le.add("prefer questions")                       # both wrote the same thing
        le.add("Avoid red")
    sync(a, b, c, times=3)
    assert [sorted(t.lower() for t in texts(x)) for x in team] == [["avoid red", "prefer questions"]] * 3
    assert all(list(texts(x, ce.book())) == ["Avoid the word secret"] for x in team)
    pid = texts(c)["Avoid red"]["id"]
    with c:
        le.edit(pid, remove=True)
    sync(c, a, b)
    for x in team:
        with x:
            assert "Avoid red" not in texts(x) and "Avoid red" in le.load()["deleted"]
    with a:
        le.add("Avoid red")                              # the team changed its mind
    sync(a, b, c, times=2)
    for x in team:
        with x:
            assert "Avoid red" in texts(x) and "Avoid red" not in le.load()["deleted"]


def test_each_computer_learns_from_its_own_choices_only(team, ce):  # noqa: F811
    from app import clip_covers_learning as le
    a, b, c = team
    with a:
        for k in range(3):
            le.note(f"choice {k}")
    sync(a, b, c)
    with b:
        assert len(le.load()["choices"]) == 3 and le.page()["waiting"] == 0
    with a:
        assert le.page()["waiting"] == 3
        le._put_in({"preferences": [{"text": "Prefer blue", "about": "texts", "evidence": [x["id"] for x in le.load()["choices"]]}]}, [x["id"] for x in le.load()["choices"]])
    sync(a, b, c)
    assert le.used(texts(b)["Prefer blue"])
    with a:
        assert le.page()["waiting"] == 0


# ------------------------------------------------------------------ photos and finished thumbnails

def photo(c, person, colour):
    from app import clip_covers as cc
    with c:
        d = cc.photos_dir() / person
        d.mkdir(exist_ok=True)
        Image.new("RGB", (300, 300), colour).save(d / f"{colour}.png")
        cc.scan_photos()
        st = cc.load()
        next(v for v in st["photos"].values() if v["file"].endswith(f"{colour}.png"))["expression"] = "smiling"
        cc.save(st)


def test_photos_are_everywhere_with_what_is_known_about_them(team, ce):  # noqa: F811
    from app import clip_covers as cc
    from app import clip_drive_photos as dp
    a, b, c = team
    photo(a, "Dr. X", "red")
    photo(a, "Guest of clip 9", "blue")                  # nobody knows yet who that is
    sync(a, b, c, times=2)
    for x in (b, c):
        with x:
            v = list(cc.scan_photos().values())
            assert [(p["person"], p["expression"]) for p in v] == [("Dr. X", "smiling")] and (cc.root() / v[0]["file"]).is_file()
    with c:
        dp.belongs_to(next(iter(cc.load()["photos"])), "Dr. Y")
    sync(c, a, b)
    with b:
        assert [v["person"] for v in cc.scan_photos().values()] == ["Dr. Y"]
    with b:
        dp.remove(next(iter(cc.load()["photos"])))
    sync(b, a, c)
    with a:
        assert [v["person"] for v in cc.scan_photos().values()] == ["Guest of clip 9"]
    with c:
        assert not cc.scan_photos() and list((cc.root() / "Removed Photos").rglob("*.png"))


def test_finished_thumbnails_are_shown_to_the_others(team, ce):  # noqa: F811
    from app import clip_covers as cc
    from app import shared
    a, b, c = team
    with a:
        Image.new("RGB", (160, 90), "red").save(cc.final_dir() / "clip 7 - YouTube thumbnail 1 - WHY (4K).jpg")
    sync(a, b, c, times=2)
    with b:
        got = shared.status()["thumbnails"]
        assert [(x["name"], x["made_by"]) for x in got] == [("clip 7 - YouTube thumbnail 1 - WHY (4K).jpg", "Shashank")] and cc.file_path(got[0]["file"]).is_file()
    with a:
        assert shared.status()["thumbnails"] == []


# ------------------------------------------------------------------ connecting

def test_existing_work_on_all_three_is_joined(ce, tmp_path, monkeypatch):  # noqa: F811
    from app import carousels_setup, shared
    monkeypatch.setattr(shared, "start", lambda: None)
    drive = tmp_path / "My Drive"
    (drive / shared.NAME).mkdir(parents=True)
    monkeypatch.setenv("PB_SHARED_LOOK", str(drive))
    three = [Computer(n, tmp_path, drive / shared.NAME, monkeypatch) for n in ("A", "B", "C")]
    for x in three:
        with x:
            carousels_setup.allow()
            made(ce, f"Made by {x.name}.")
            assert shared.look() == {} and shared.status()["found"] == [str(drive / shared.NAME)]
            shared.connect(shared.status()["found"][0], x.name)
    sync(*three, times=3)
    for x in three:
        with x:
            assert len(ce.load()["carousels"]) == 3 and len(ce.load()["sources"]) == 3 and shared.status()["people"] == [y.name for y in three if y is not x]
    assert everything(three[0], ce) == everything(three[1], ce) == everything(three[2], ce)
    with three[0]:
        shared.disconnect()
        assert shared.look() == {} and len(ce.load()["carousels"]) == 3


def test_only_a_folder_for_sharing_can_be_connected(ce, tmp_path):  # noqa: F811
    from app import shared
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "holiday.jpg").write_text("x")
    for folder in ("", "relative", str(tmp_path / "nowhere"), str(tmp_path / "other"), str(tmp_path / "ws" / "Podcast Brain")):
        with pytest.raises(shared.SharingProblem):
            shared.connect(folder, "Sakshi")
    with pytest.raises(shared.SharingProblem, match="name"):
        shared.connect(str(tmp_path), " ")


def test_thirty_days_later_it_is_let_go(team, ce, monkeypatch):  # noqa: F811
    from app import shared
    a, b, c = team
    with a:
        cid = made(ce)["id"]
    sync(a, b, c)
    with a:
        ce.remove(cid)
    sync(a, b, c)
    real = shared._days
    monkeypatch.setattr(shared, "_days", lambda at: real(at) + 31)
    sync(a, b, c, times=3)
    with a:
        assert shared.status()["deleted"] == []
    assert not list(a.drive.rglob("overview*")) and all(not page(x, ce) for x in team)
