# slowcontrol_cli

Build slow-control register configs (`conf.yaml`) from register names, check them
against the chip's register map, and optionally read or write those registers
through the micromanager REST server.

Instead of writing this by hand:

```python
config = {"ClocksAndResets": {"Global": {"pusm_run": 0, "pusm_state": 0}}}
contents = yaml.safe_dump(config, sort_keys=False)
file_conf = {"file": ("conf.yaml", contents.encode("utf-8"))}
```

you run:

```bash
slowcontrol_cli.py -r ClocksAndResets.Global.pusm_run -r '*pusm_state'
```

## Setup

Requires Python 3.10+, `PyYAML`, and `requests` (only needed for `--read` / `--write`).

```bash
pip install pyyaml requests
```

Add the `bin` directory to your `PATH` (e.g. in `~/.bashrc`):

```bash
export PATH="/path/to/slow-control-cli/bin:$PATH"
```

Or symlink the script into a directory already on your `PATH`:

```bash
ln -s /path/to/slow-control-cli/bin/slowcontrol_cli.py ~/.local/bin/
```

The script finds the `slowcontrol_config/` package next to `bin/`, so keep the two
together if you move the project.

## Usage

```
slowcontrol_cli.py [-r NAME[:VALUE] ...] [CHIP] [--list | --read | --write]
                   [--url URL] [--train TRAIN ...] [--hwcfg HWCFG] [--deactivate]
                   [--no-cache]
```

### Selecting registers: `-r`

`-r` can be repeated. Each one is either:

- **A full register name:** `ClocksAndResets.Global.pusm_run`
- **A wildcard pattern**, matched against the full name. Every match is included:
  - `*pusm_state` → `ClocksAndResets.Global.pusm_state`
  - `ERx.??.enable` → the `enable` register on all 12 ERx channels
  - `CH?.EN` (with `--vtrx`) → `CH1.EN` … `CH4.EN`

  Wildcards are `*` (anything), `?` (one character) and `[...]` (one of a set).

Add `:VALUE` to set the value; without it the value is `0`. Values may be decimal
or hex: `-r ClocksAndResets.Global.pusm_run:1`, `-r 'CH2.BIAS:0x30'`.
If the same register is given twice, the last value wins.

Partial names such as `ClocksAndResets.Global` are not registers and are rejected.
An unknown name exits with an error and suggests similar names.

> **Quote patterns that contain `*`, `?` or `[`**, e.g. `-r '*pusm_state'`.
> Otherwise the shell may replace them with matching file names in the current
> directory before the script sees them.

### Choosing the chip

Pick one; the default is `--econd`. The chip decides which register map names are
checked against and which server type is used for `--read` / `--write`.

| Flags | Register map | Server type | Example register |
|---|---|---|---|
| `--econd` (default) | `ECOND_I2C_params_regmap.json` | `econ_d` | `ClocksAndResets.Global.pusm_run` |
| `--econt` | `ECONT_I2C_params_regmap.json` | `econ_t` | `Algo.Global.tmr_err_cnt_alg` |
| `--roc`, `--hgcroc`, `--hgcroc_si`, `--roc_si` | `si_rocv3b_regmap.yaml` | `hgcroc_si` | `DigitalHalf.0.Bx_offset` |
| `--roc_sipm`, `--hgcroc_sipm` | `sipm_rocv3b_regmap.yaml` | `hgcroc_sipm` | `ch.12.Adc_pedestal` |
| `--lpgbt` | `lpgbt_regmap.yaml` | `lpgbt` | `CHIPCONFIG` |
| `--daq` | `lpgbt_regmap.yaml` | `daq` | `CHIPCONFIG` |
| `--trig` | `lpgbt_regmap.yaml` | `trg` | `CHIPCONFIG` |
| `--gbtsca` | `gbtsca_commandmap.yaml` | `gbt_sca` | `ADC.MUX` |
| `--vtrx` | `vtrx_regmap.yaml` | `vtrxp` | `CH1.EN`, `UID` |

Register names follow the structure of each map:

- **ECON-D / ECON-T:** block, instance, register, and sometimes an index, e.g.
  `ChAligner.00.user_word.01`.
- **HGCROC:** block, number, parameter, e.g. `DigitalHalf.0.Bx_offset`. The numbers
  stay numbers in the output YAML (`0:` rather than `'0':`).
- **lpGBT:** the register name only, e.g. `CHIPCONFIG`.
- **GBT-SCA:** channel and block, e.g. `ADC.MUX`. Only `I2C0` is in the map;
  `I2C1`–`I2CF` are not accepted.
- **VTRx+:** channel and field (`CH1.EN`), or a register on its own (`UID`, `SEUCNT`).

Use `--list` to see the exact names.

### Actions

With no action flag, the tool prints the `conf.yaml` contents:

```bash
slowcontrol_cli.py -r ClocksAndResets.Global.pusm_run -r '*pusm_state'
```
```yaml
ClocksAndResets:
  Global:
    pusm_run: 0
    pusm_state: 0
```

**`--list`** prints matching register names, one per line, without values. With no
`-r`, it lists every register for the chip.

```bash
slowcontrol_cli.py --list -r '*pusm_state*'
```
```
ClocksAndResets.Global.pusm_state_upset_action_rst
ClocksAndResets.Global.pusm_state_forced
ClocksAndResets.Global.pusm_state_upset_action_counter
ClocksAndResets.Global.pusm_state
```

```bash
slowcontrol_cli.py --list --vtrx
```

**`--read`** and **`--write`** send the config to the server and print the `data`
field of the JSON response. Both need at least one `--train`. The server returns
YAML text for each chip, and that text is printed exactly as sent, indented under the
chip name:

```
E1_LD1-econd_e1:
  ClocksAndResets:
    Global:
      pusm_run: 1
      pusm_state: 8
```

```bash
slowcontrol_cli.py --read --train 2 -r '*pusm_state'
```

```bash
slowcontrol_cli.py --write --hgcroc_sipm --train 2 -r 'DigitalHalf.0.Adc_TH:7'
```

They POST `conf.yaml` as the multipart field `file` to:

| Action | Endpoint |
|---|---|
| `--read` | `{URL}/chips/train/{TRAIN}/type/{server type}/function/read` |
| `--write` | `{URL}/chips/train/{TRAIN}/type/{server type}/function/configure` |

`--url` defaults to `http://localhost:8082/micromanager`. If the server answers with
anything other than HTTP 200, or cannot be reached, the tool prints the error and
exits with status 1. Requests time out after 30 seconds.

`--train` can be repeated. `--read` / `--write` then run on each train in turn, and
each result is printed under a `train N:` heading. The tool stops at the first train
that fails.

```bash
slowcontrol_cli.py --read --train 0 --train 1 -r '*pusm_state'
```

`--list`, `--read` and `--write` cannot be combined.

### Starting the server: `--hwcfg`

`--hwcfg HWCFG` starts the server with a hardware config and attaches the trains
given with `--train`. It sends, in order:

| Request | JSON body |
|---|---|
| `POST {URL}/cassettes` | `{"hardware_cfg": HWCFG}` |
| `POST {URL}/cassettes/attach` | `{"trains": ["0", "1", ...]}` |

and prints `Server is running...` after the first succeeds. Train names are sent as
strings. If either request fails, the tool prints the error and exits with status 1.

Use it on its own just to set up:

```bash
slowcontrol_cli.py --hwcfg cfg/hw.yaml --train 0 --train 1
```

or together with `--read` / `--write`. The setup runs first, then the read or
write on each train:

```bash
slowcontrol_cli.py --hwcfg cfg/hw.yaml --train 0 --train 1 --read -r '*pusm_state'
```

The `-r` registers are checked before anything is sent, so a typo doesn't leave the
server half set up. `--hwcfg` needs at least one `--train` and cannot be used with
`--list`.

### Shutting the server down: `--deactivate`

`--deactivate` deactivates all trains and removes the cassettes. It sends, in order:

| Request | JSON body |
|---|---|
| `POST {URL}/cassettes/deactivate_all` | `{"trains": []}` |
| `DELETE {URL}/cassettes` | |

and prints `Server deactivated.` when both succeed. It needs neither `-r` nor
`--train`:

```bash
slowcontrol_cli.py --deactivate
```

It always runs **last**, so one command can set up, work and tear down:

```bash
slowcontrol_cli.py --hwcfg cfg/hw.yaml --train 0 --write -r '*pusm_run:1' --deactivate
```

If an earlier `--hwcfg`, `--read` or `--write` request fails, the error is printed
and `--deactivate` still runs, so the server isn't left running; the exit status is
then 1. It is skipped only when the arguments are invalid (exit status 2), because
nothing has been sent to the server. `--deactivate` cannot be used with `--list`.

### Exit status

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | A `--hwcfg`, `--read`, `--write` or `--deactivate` request failed or returned an error status |
| 2 | Bad arguments: unknown register, bad value, missing `-r` or `--train` |

## Register maps

The register maps live in `slowcontrol_config/reg_maps/`. They are **copies** of the
files in `swamp-cpp/reg_maps/`, which swamp-cpp's own build still uses. If a map
changes in swamp-cpp, copy it over again:

```bash
cp swamp-cpp/reg_maps/ECOND_I2C_params_regmap.json slowcontrol_config/reg_maps/
```

### Cache

To start quickly, the list of register names for each chip is cached in
`~/.cache/slowcontrol_config/` (or `$XDG_CACHE_HOME/slowcontrol_config/`). Set
`SLOWCONTROL_CONFIG_CACHE` to use a different directory. The cache file name includes
a hash of the map's contents, so an updated map is picked up automatically. Use
`--no-cache` to skip the cache, or delete the directory to clear it.

## Using it from Python

```python
from slowcontrol_config import CHIPS, build_config, build_file_conf, load_register_paths

paths = load_register_paths(CHIPS["econd"])
config = build_config(["ClocksAndResets.Global.pusm_run", "*pusm_state"], paths)
file_conf = build_file_conf(config)   # {"file": ("conf.yaml", b"...")}
```

`slowcontrol_config.client` has the REST requests:

- `send(url, train, ctype, "read" | "write", file_conf)` returns the response's `data`.
- `start_cassettes(url, hwcfg)` and `attach_trains(url, trains)` do the `--hwcfg` setup.
- `deactivate(url)` does the `--deactivate` teardown.

All of them raise `RequestError` on failure.

## Adding a chip

Add a `ChipSpec` entry to `_CHIP_LIST` in
[`slowcontrol_config/chips.py`](slowcontrol_config/chips.py):

```python
ChipSpec("vtrx", REG_MAPS / "vtrx_regmap.yaml", _has_address,
         flags={"--vtrx": "vtrxp"}),
```

- `regmap`: the JSON or YAML map, placed in `slowcontrol_config/reg_maps/`.
- `is_register`: a function that returns `True` for a node in the map that is a
  register. Existing ones: `_has_address`, `_is_roc_parameter`, `_has_commands`.
- `flags`: command line flags mapped to the server type each one sends.
- `skip_keys` (optional): structural keys left out of register names (GBT-SCA uses
  `{"blocks"}`).

The new flags then appear in `--help` automatically. If you change an existing
`is_register` function or `skip_keys`, increase `INDEX_VERSION` in
`slowcontrol_config/regmap.py` so cached name lists are rebuilt.

## Tests

```bash
python3 -m pytest tests -q
```

The read/write tests replace `requests.post` with a fake, so no server is needed.

## Layout

```
bin/slowcontrol_cli.py          executable entry point
slowcontrol_config/
  chips.py                      chip list: maps, flags, server types
  regmap.py                     map loading, cache, name/pattern matching
  config.py                     -r parsing, config and file_conf building
  client.py                     REST requests: setup, read, write, teardown
  cli.py                        command line arguments
  reg_maps/                     register maps (copied from swamp-cpp)
tests/test_slowcontrol_config.py
```
