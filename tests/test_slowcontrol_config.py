import json

import pytest
import yaml

from slowcontrol_config import CHIPS, RegisterError, build_config, build_file_conf, load_register_paths, parse_spec, resolve
from slowcontrol_config.chips import ChipSpec
from slowcontrol_config.cli import main, make_parser

ECOND = CHIPS["econd"]


@pytest.fixture(scope="module")
def paths():
    return load_register_paths(ECOND, use_cache=False)


def test_user_example_matches_handwritten_file_conf(paths):
    config = build_config(["ClocksAndResets.Global.pusm_run", "ClocksAndResets.Global.pusm_state"], paths)
    expected = {"ClocksAndResets": {"Global": {"pusm_run": 0, "pusm_state": 0}}}
    assert config == expected
    contents = yaml.safe_dump(expected, sort_keys=False)
    assert build_file_conf(config) == {"file": ("conf.yaml", contents.encode("utf-8"))}


def test_glob_single_match(paths):
    assert resolve("*pusm_state", paths) == [("ClocksAndResets", "Global", "pusm_state")]


def test_glob_expands_all_channels(paths):
    matches = resolve("ERx.??.enable", paths)
    assert [m[1] for m in matches] == [f"{i:02d}" for i in range(12)]


def test_values_go_in_lowest_key(paths):
    config = build_config(["ClocksAndResets.Global.pusm_run:5", "ChAligner.00.user_word.01:0x10"], paths)
    assert config["ClocksAndResets"]["Global"]["pusm_run"] == 5
    assert config["ChAligner"]["00"]["user_word"]["01"] == 16


def test_later_spec_overrides(paths):
    config = build_config(["*pusm_run:1", "ClocksAndResets.Global.pusm_run:2"], paths)
    assert config["ClocksAndResets"]["Global"]["pusm_run"] == 2


def test_partial_path_is_not_a_register(paths):
    with pytest.raises(RegisterError):
        resolve("ClocksAndResets.Global", paths)


def test_unknown_register_suggests(paths):
    with pytest.raises(RegisterError, match="pusm_state"):
        resolve("ClocksAndResets.Global.pusm_stat", paths)


def test_bad_value():
    with pytest.raises(ValueError, match="invalid value"):
        parse_spec("ClocksAndResets.Global.pusm_run:abc")


def test_cli_returns_file_conf(capsys):
    file_conf = main(["-r", "ClocksAndResets.Global.pusm_run", "-r", "*pusm_state", "--no-cache"])
    out = capsys.readouterr().out
    assert yaml.safe_load(out) == {"ClocksAndResets": {"Global": {"pusm_run": 0, "pusm_state": 0}}}
    assert file_conf["file"][1].decode() == out


def test_cli_unknown_register_exits():
    with pytest.raises(SystemExit) as exc:
        main(["-r", "Nope.Global.x", "--no-cache"])
    assert exc.value.code == 2


def test_cache_roundtrip_and_invalidation(tmp_path):
    regmap = tmp_path / "chip.yaml"
    regmap.write_text("Blk:\n  0:\n    reg_a: {address: 1}\n")
    chip = ChipSpec("test", regmap, lambda n: "address" in n)
    cache = tmp_path / "cache"

    assert load_register_paths(chip, cache_dir=cache) == [("Blk", 0, "reg_a")]  # int key kept
    files = list(cache.glob("test-*.json"))
    assert len(files) == 1

    files[0].write_text(json.dumps([["From", "cache"]]))
    assert load_register_paths(chip, cache_dir=cache) == [("From", "cache")]

    regmap.write_text("Blk:\n  0:\n    reg_b: {address: 2}\n")
    assert load_register_paths(chip, cache_dir=cache) == [("Blk", 0, "reg_b")]
    assert len(list(cache.glob("test-*.json"))) == 2


@pytest.mark.parametrize("chip", sorted(CHIPS))
def test_every_chip_regmap_loads(chip):
    paths = load_register_paths(CHIPS[chip], use_cache=False)
    assert len(paths) > 0


@pytest.mark.parametrize("chip,spec,expected", [
    ("econt", "Algo.Global.tmr_err_cnt_alg", {"Algo": {"Global": {"tmr_err_cnt_alg": 0}}}),
    ("roc_si", "DigitalHalf.0.Bx_offset:3", {"DigitalHalf": {0: {"Bx_offset": 3}}}),
    ("roc_sipm", "DigitalHalf.1.Adc_TH", {"DigitalHalf": {1: {"Adc_TH": 0}}}),
    ("lpgbt", "CHIPCONFIG:128", {"CHIPCONFIG": 128}),
    ("gbtsca", "ADC.MUX", {"ADC": {"MUX": 0}}),
    ("vtrx", "CH2.BIAS:0x30", {"CH2": {"BIAS": 48}}),
    ("vtrx", "UID", {"UID": 0}),
])
def test_chip_register_paths(chip, spec, expected):
    paths = load_register_paths(CHIPS[chip], use_cache=False)
    assert build_config([spec], paths) == expected


@pytest.mark.parametrize("flag,chip,ctype", [
    ("--econd", "econd", "econ_d"), ("--econt", "econt", "econ_t"),
    ("--roc", "roc_si", "hgcroc_si"), ("--hgcroc", "roc_si", "hgcroc_si"),
    ("--hgcroc_si", "roc_si", "hgcroc_si"), ("--roc_si", "roc_si", "hgcroc_si"),
    ("--roc_sipm", "roc_sipm", "hgcroc_sipm"), ("--hgcroc_sipm", "roc_sipm", "hgcroc_sipm"),
    ("--lpgbt", "lpgbt", "lpgbt"), ("--daq", "lpgbt", "daq"), ("--trig", "lpgbt", "trg"),
    ("--gbtsca", "gbtsca", "gbt_sca"),
    ("--vtrx", "vtrx", "vtrxp"),
])
def test_chip_flags(flag, chip, ctype):
    assert make_parser().parse_args(["-r", "x", flag]).target == (chip, ctype)


def test_chip_flags_exclusive_and_default():
    assert make_parser().parse_args(["-r", "x"]).target == ("econd", "econ_d")
    with pytest.raises(SystemExit):
        make_parser().parse_args(["-r", "x", "--econd", "--roc"])


# --list

def test_list_one_per_line_no_values(capsys):
    names = main(["--list", "-r", "*pusm_state", "-r", "ClocksAndResets.Global.pusm_run:5", "--no-cache"])
    assert capsys.readouterr().out == "ClocksAndResets.Global.pusm_state\nClocksAndResets.Global.pusm_run\n"
    assert names == ["ClocksAndResets.Global.pusm_state", "ClocksAndResets.Global.pusm_run"]


def test_list_dedupes_and_lists_all_without_r(capsys):
    assert main(["--list", "-r", "*pusm_state", "-r", "*.pusm_state", "--no-cache"]) == [
        "ClocksAndResets.Global.pusm_state"]
    capsys.readouterr()
    assert len(main(["--list", "--vtrx", "--no-cache"])) == len(load_register_paths(CHIPS["vtrx"], use_cache=False))


def test_register_required_without_list():
    with pytest.raises(SystemExit) as exc:
        main(["--econd", "--no-cache"])
    assert exc.value.code == 2


# --read / --write

class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code, self._payload, self.text = status_code, payload, text

    def json(self):
        return self._payload

    def raise_for_status(self):
        import requests
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)


@pytest.fixture
def fake_post(monkeypatch):
    import requests
    calls = []
    response = {"value": FakeResponse(200, {"data": {"ClocksAndResets": {"Global": {"pusm_state": 8}}}})}

    def post(url, files=None, json=None, timeout=None):
        calls.append((url, files if files is not None else json))
        for fragment, resp in response.get("by_url", {}).items():
            if url.endswith(fragment):
                return resp
        return response["value"]

    def delete(url, timeout=None):
        calls.append((url, "DELETE"))
        for fragment, resp in response.get("by_url", {}).items():
            if url.endswith(fragment):
                return resp
        return response["value"]

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(requests, "delete", delete)
    return calls, response


@pytest.mark.parametrize("action,function", [("--read", "read"), ("--write", "configure")])
def test_read_write_posts_file_conf(fake_post, capsys, action, function):
    calls, _ = fake_post
    data = main([action, "--train", "3", "-r", "*pusm_state", "--no-cache"])
    url, files = calls[0]
    assert url == f"http://localhost:8082/micromanager/chips/train/3/type/econ_d/function/{function}"
    assert files == build_file_conf({"ClocksAndResets": {"Global": {"pusm_state": 0}}})
    assert data == {"ClocksAndResets": {"Global": {"pusm_state": 8}}}
    assert yaml.safe_load(capsys.readouterr().out) == data


def test_read_uses_url_and_ctype(fake_post, capsys):
    calls, _ = fake_post
    main(["--read", "--trig", "--url", "http://host:1/mm/", "--train", "0", "-r", "CHIPCONFIG", "--no-cache"])
    assert calls[0][0] == "http://host:1/mm/chips/train/0/type/trg/function/read"


def test_read_requires_train():
    with pytest.raises(SystemExit) as exc:
        main(["--read", "-r", "*pusm_state", "--no-cache"])
    assert exc.value.code == 2


def test_non_200_is_error(fake_post, capsys):
    _, response = fake_post
    response["value"] = FakeResponse(500, text="boom")
    with pytest.raises(SystemExit) as exc:
        main(["--write", "--train", "1", "-r", "*pusm_state", "--no-cache"])
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "HTTP 500" in err and "boom" in err


def test_list_and_read_are_exclusive():
    with pytest.raises(SystemExit):
        make_parser().parse_args(["--list", "--read"])


# --hwcfg and several trains

HW = "http://localhost:8082/micromanager"


def test_hwcfg_alone_starts_and_attaches(fake_post, capsys):
    calls, _ = fake_post
    assert main(["--hwcfg", "cfg/system.yaml", "--train", "0", "--train", "1"]) is None
    assert calls == [
        (f"{HW}/cassettes", {"hardware_cfg": "cfg/system.yaml"}),
        (f"{HW}/cassettes/attach", {"trains": ["0", "1"]}),
    ]
    assert capsys.readouterr().out == "Server is running...\n"


def test_hwcfg_then_read_on_each_train(fake_post, capsys):
    calls, _ = fake_post
    data = main(["--hwcfg", "hw.yaml", "--read", "--train", "0", "--train", "1", "-r", "*pusm_state", "--no-cache"])
    assert [c[0] for c in calls] == [
        f"{HW}/cassettes", f"{HW}/cassettes/attach",
        f"{HW}/chips/train/0/type/econ_d/function/read",
        f"{HW}/chips/train/1/type/econ_d/function/read",
    ]
    out = capsys.readouterr().out
    assert out.startswith("Server is running...\ntrain 0:\n")
    assert "train 1:" in out
    assert set(data) == {"0", "1"}


def test_hwcfg_failure_stops_before_attach(fake_post, capsys):
    calls, response = fake_post
    response["by_url"] = {"/cassettes": FakeResponse(500, text="bad cfg")}
    with pytest.raises(SystemExit) as exc:
        main(["--hwcfg", "hw.yaml", "--train", "0"])
    assert exc.value.code == 1
    assert len(calls) == 1
    captured = capsys.readouterr()
    assert "HTTP 500" in captured.err and "bad cfg" in captured.err
    assert "Server is running" not in captured.out


def test_attach_failure_is_error(fake_post, capsys):
    _, response = fake_post
    response["by_url"] = {"/attach": FakeResponse(404, text="no train")}
    with pytest.raises(SystemExit) as exc:
        main(["--hwcfg", "hw.yaml", "--train", "7"])
    assert exc.value.code == 1
    assert "no train" in capsys.readouterr().err


def test_bad_register_fails_before_hwcfg(fake_post):
    calls, _ = fake_post
    with pytest.raises(SystemExit) as exc:
        main(["--hwcfg", "hw.yaml", "--read", "--train", "0", "-r", "Nope.x", "--no-cache"])
    assert exc.value.code == 2
    assert calls == []


@pytest.mark.parametrize("argv", [
    ["--hwcfg", "hw.yaml"],                               # no --train
    ["--hwcfg", "hw.yaml", "--train", "0", "--list"],     # not with --list
    ["--read", "--train", "0"],                           # --read still needs -r
])
def test_hwcfg_argument_errors(argv):
    with pytest.raises(SystemExit) as exc:
        main(argv + ["--no-cache"])
    assert exc.value.code == 2


# --deactivate

DEACTIVATE_CALLS = [
    (f"{HW}/cassettes/deactivate_all", {"trains": []}),
    (f"{HW}/cassettes", "DELETE"),
]


def test_deactivate_alone(fake_post, capsys):
    calls, _ = fake_post
    assert main(["--deactivate"]) is None
    assert calls == DEACTIVATE_CALLS
    assert capsys.readouterr().out == "Server deactivated.\n"


def test_deactivate_runs_last(fake_post, capsys):
    calls, _ = fake_post
    main(["--hwcfg", "hw.yaml", "--train", "0", "--write", "-r", "*pusm_run:1", "--deactivate", "--no-cache"])
    assert [c[0] for c in calls[:3]] == [
        f"{HW}/cassettes", f"{HW}/cassettes/attach", f"{HW}/chips/train/0/type/econ_d/function/configure"]
    assert calls[3:] == DEACTIVATE_CALLS
    assert capsys.readouterr().out.endswith("Server deactivated.\n")


def test_deactivate_runs_after_failed_read(fake_post, capsys):
    calls, response = fake_post
    response["by_url"] = {"/function/read": FakeResponse(500, text="read broke")}
    with pytest.raises(SystemExit) as exc:
        main(["--read", "--train", "0", "-r", "*pusm_state", "--deactivate", "--no-cache"])
    assert exc.value.code == 1
    assert calls[1:] == DEACTIVATE_CALLS
    captured = capsys.readouterr()
    assert "read broke" in captured.err
    assert "Server deactivated." in captured.out


def test_deactivate_failure_is_error(fake_post, capsys):
    _, response = fake_post
    response["by_url"] = {"/deactivate_all": FakeResponse(500, text="stuck")}
    with pytest.raises(SystemExit) as exc:
        main(["--deactivate"])
    assert exc.value.code == 1
    assert "stuck" in capsys.readouterr().err


def test_deactivate_not_with_list(fake_post):
    with pytest.raises(SystemExit) as exc:
        main(["--list", "--deactivate", "--no-cache"])
    assert exc.value.code == 2


# Output of --read / --write results

CHIP_TEXT = "ClocksAndResets:\n  Global:\n    test_output_select:\n      00: 0\n      08: 1\n    pusm_state: 8"


def test_chip_yaml_text_printed_verbatim(fake_post, capsys):
    _, response = fake_post
    response["value"] = FakeResponse(200, {"data": {"E1_LD1-econd_e1": CHIP_TEXT}})
    data = main(["--read", "--train", "E1_LD1", "-r", "Clocks*", "--no-cache"])
    assert capsys.readouterr().out == (
        "E1_LD1-econd_e1:\n"
        "  ClocksAndResets:\n"
        "    Global:\n"
        "      test_output_select:\n"
        "        00: 0\n"
        "        08: 1\n"
        "      pusm_state: 8\n"
    )
    assert data == {"E1_LD1-econd_e1": CHIP_TEXT}  # returned unchanged


def test_several_chips_each_get_a_header(fake_post, capsys):
    _, response = fake_post
    response["value"] = FakeResponse(200, {"data": {
        "chip_a": "X:\n  y: 1\n", "chip_b": "X:\n  y: 2", "status": "ok"}})
    main(["--read", "--train", "T", "-r", "*pusm_state", "--no-cache"])
    assert capsys.readouterr().out == "chip_a:\n  X:\n    y: 1\nchip_b:\n  X:\n    y: 2\nstatus: ok\n"
