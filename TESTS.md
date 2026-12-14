# docdrift: test results (13 Dec 2026)

## 1. Unit tests
`python3 -m pytest -q` → **69 passed in 0.39s** (Python 3.12, no dependencies).

| File | What it covers |
|------|----------------|
| tests/test_google.py | add with type from annotation, remove, reorder, insert after the previous param, new Args before Returns, add Returns + Raises, remove Returns on `-> None`, Raises appended, `raise err` / `NotImplementedError` ignored, closing quotes on a text line (split and re-joined), blank-separated entries, free text in Args, empty section dropped, `r'''` docstrings, `--ignore`, `**kwargs` keys kept, nested parentheses in types, forgotten colon, rename keeps the description, rename takes the new annotation and keeps `, optional`, look-alike rename among several new params |
| tests/test_numpy.py | add/remove/reorder, new Parameters/Returns before Raises, combined `x, y : int`, Returns removed, short docstrings skipped, unknown underlined titles (`Warning`), a name list wrapped over 2 lines, rename (+ annotation) |
| tests/test_sphinx.py | add/remove/reorder with `:type:`, `*args`/`**kwargs`, Returns/rtype/raises added, `:param int a:` multiline, Returns/rtype removed, rename of `:param` + `:type` (+ annotation) |
| tests/test_signatures.py | self/cls skipped (not for `@staticmethod`), multiline signature + decorators + async + kw-only, `*args` named with or without stars, pos-only/kw-only, short/missing docstrings skipped, generators/properties/`__init__`/`@overload`, nested functions reported apart, `return None`, CRLF kept, raise/return in a nested function not counted for the outer one, abstract stubs |
| tests/test_diff_mode.py | real git repos in tmp: full mode sees legacy drift, `--base` only the changed function, unrelated change → exit 0, `fix --base` leaves legacy code alone, `suggest --json` inside the hunk = suggestion, outside = diff comment on the def line, unified diff parsing (pure deletions), bad ref → exit 2 |
| tests/test_suggest.py | minimal span (replace, pure insertion, pure deletion), fence longer than backticks inside, multi-line range has `start_line` |
| tests/test_github.py | one review posted (URL, payload, auth header), already-posted suggestions skipped, fork PR → annotations without API calls, HTTP 403 → annotations, nothing to post |

The action's shell script was also run locally, extracted from action.yml:
- `mode: check`: annotations, exit 1 with fail-on-drift.
- `mode: suggest` on a fork PR: annotations.
- `mode: commit` against a local bare remote: it pushed `docs: sync docstrings with signatures (docdrift)` with the fixed docstring.

The real GitHub REST call is exercised with a mock here, and live on a pull request in a public test repo (see section 4).

## 2. Real repos, diff mode (signature changes committed on top of upstream)
Shallow clones:
- Textualize/rich @ 3a109cc (Google style)
- psf/requests @ 76dfda3 (Sphinx)
- pvlib/pvlib-python @ 35069d1 (NumPy)

One commit per repo:
- rich: `cell_len` renamed `unicode_version` → `version`; `Console.export_text` gained a kw-only
  `strip` and a `raise ValueError`.
- requests: `api.get` gained `timeout`; `Session.get_adapter` gained `default`;
  `Session.mount` gained `replace`.
- pvlib: `aoi` gained `degrees` (signature now on 2 lines); `beam_component` swapped
  `surface_tilt` and `surface_azimuth`.

### `docdrift check --base HEAD~1`
```text
===== rich: docdrift check --base HEAD~1
rich/cells.py:98: DD101 cell_len: parameter 'version' is not documented
rich/cells.py:98: DD102 cell_len: docstring documents 'unicode_version', which is not in the signature (renamed to 'version'? its description is kept)
rich/console.py:2186: DD101 Console.export_text: parameter 'strip' is not documented
rich/console.py:2186: DD301 Console.export_text: raises ValueError, which is not in Raises

4 problem(s) in 2 changed functions. Run `docdrift fix --base HEAD~1` to fix them.
===== requests: docdrift check --base HEAD~1
src/requests/api.py:74: DD101 get: parameter 'timeout' is not documented
src/requests/sessions.py:870: DD101 Session.get_adapter: parameter 'url' is not documented
src/requests/sessions.py:870: DD101 Session.get_adapter: parameter 'default' is not documented
src/requests/sessions.py:870: DD301 Session.get_adapter: raises InvalidSchema, which is not in Raises

4 problem(s) in 2 changed functions. Run `docdrift fix --base HEAD~1` to fix them.
===== pvlib-python: docdrift check --base HEAD~1
pvlib/irradiance.py:212: DD101 aoi: parameter 'degrees' is not documented
pvlib/irradiance.py:249: DD103 beam_component: parameters are documented in a different order than the signature

2 problem(s) in 2 changed functions. Run `docdrift fix --base HEAD~1` to fix them.
```
- **Noise avoided:** the same touched files hold 20 (rich), 16 (requests) and 11 (pvlib) legacy
  findings in full mode. Diff mode showed none of them.
- `Session.mount` has a summary-only docstring, so it was skipped, as pydoclint does with
  `--skip-checking-short-docstrings`.
- `Session.get_adapter` shows legacy drift (`url`, `InvalidSchema`) because that function was
  touched.

### `docdrift suggest --json --base HEAD~1 --head HEAD`: suggestion or comment?
| Repo | Function | Docstring lines to change | Anchor line | Delivered as |
|------|----------|---------------------------|-------------|--------------|
| rich | `cell_len` | 103-103 | 98 | comment |
| rich | `Console.export_text` | 2195-2197 | 2186 | comment |
| requests | `get` | 84-84 | 74 | comment |
| requests | `Session.get_adapter` | 874-874 | 870 | comment |
| pvlib-python | `aoi` | 229-229 | 212 | comment |
| pvlib-python | `beam_component` | 256-259 | 249 | comment |

**0 of 6 could be one-click suggestions.** GitHub only takes review comments on lines inside the
diff hunks (changed lines ±3 lines of context). A pure signature change leaves the Args block more
than 3 lines below. Suggestions do appear when the author also edited the docstring; the unit test
`test_suggest_json_is_a_one_click_suggestion_inside_the_hunk` covers that case. So for the common
case the PR gets a diff comment on the signature line, and `mode: commit` is the zero-click fix.

Example comment (rich), as posted:
````text
--- rich/cells.py:98-98 (comment)
**docdrift** · docstring of `cell_len` is out of step with its signature:
- `DD101` parameter 'version' is not documented
- `DD102` docstring documents 'unicode_version', which is not in the signature (renamed to 'version'? its description is kept)

The docstring (lines 103-103) is outside this diff, so GitHub can't take a one-click suggestion there. Run `docdrift fix` or apply:

```diff
-        unicode_version: Unicode version, `"auto"` to auto detect, `"latest"` for the latest unicode version.
+        version: Unicode version, `"auto"` to auto detect, `"latest"` for the latest unicode version.
```
<!-- docdrift:rich/cells.py:cell_len:d7e1bcad1b3a -->

--- rich/console.py:2186-2186 (comment)
**docdrift** · docstring of `Console.export_text` is out of step with its signature:
- `DD101` parameter 'strip' is not documented
- `DD301` raises ValueError, which is not in Raises

The docstring (lines 2195-2197) is outside this diff, so GitHub can't take a one-click suggestion there. Run `docdrift fix` or apply:

```diff
-
-        Returns:
-            str: String containing console contents.
+            strip (bool): TODO
+
+        Returns:
+            str: String containing console contents.
+
+        Raises:
+            ValueError: TODO
```
<!-- docdrift:rich/console.py:Console.export_text:890a948c9eb7 -->
````

Example with a reorder (pvlib):
````text
--- pvlib/irradiance.py:212-212 (comment)
**docdrift** · docstring of `aoi` is out of step with its signature:
- `DD101` parameter 'degrees' is not documented

The docstring (lines 229-229) is outside this diff, so GitHub can't take a one-click suggestion there. Run `docdrift fix` or apply:

```diff
         Solar azimuth angle. See :term:`solar_azimuth`. [°]
+    degrees
+        TODO
```
<!-- docdrift:pvlib/irradiance.py:aoi:c7a90b7fdd07 -->

--- pvlib/irradiance.py:249-249 (comment)
**docdrift** · docstring of `beam_component` is out of step with its signature:
- `DD103` parameters are documented in a different order than the signature

The docstring (lines 256-259) is outside this diff, so GitHub can't take a one-click suggestion there. Run `docdrift fix` or apply:

```diff
-    surface_tilt : numeric
-        Panel tilt from horizontal. See :term:`surface_tilt`. [°]
-    surface_azimuth : numeric
-        Panel azimuth. See :term:`surface_azimuth`. [°]
+    surface_azimuth : numeric
+        Panel azimuth. See :term:`surface_azimuth`. [°]
+    surface_tilt : numeric
+        Panel tilt from horizontal. See :term:`surface_tilt`. [°]
```
<!-- docdrift:pvlib/irradiance.py:beam_component:6fbddecb30bc -->
````

### `docdrift fix --base HEAD~1`, then `check` again
All 6 functions were fixed. The second check said "No docstring drift in changed functions" in all
3 repos, and every changed file still parses.
```diff
diff --git a/rich/cells.py b/rich/cells.py
index e15640f..6f1870e 100644
--- a/rich/cells.py
+++ b/rich/cells.py
@@ -100,7 +100,7 @@ def cell_len(text: str, version: str = "auto") -> int:
 
     Args:
         text: String to measure.
-        unicode_version: Unicode version, `"auto"` to auto detect, `"latest"` for the latest unicode version.
+        version: Unicode version, `"auto"` to auto detect, `"latest"` for the latest unicode version.
 
     Returns:
         Length of string in terminal cells.
diff --git a/rich/console.py b/rich/console.py
index 3c6548a..00d280a 100644
--- a/rich/console.py
+++ b/rich/console.py
@@ -2192,10 +2192,14 @@ class Console:
             clear (bool, optional): Clear record buffer after exporting. Defaults to ``True``.
             styles (bool, optional): If ``True``, ansi escape codes will be included. ``False`` for plain text.
                 Defaults to ``False``.
+            strip (bool): TODO
 
         Returns:
             str: String containing console contents.
 
+        Raises:
+            ValueError: TODO
+
         """
         if strip and styles:
             raise ValueError("strip and styles are exclusive")

diff --git a/src/requests/api.py b/src/requests/api.py
index 11ee52a..aa72940 100644
--- a/src/requests/api.py
+++ b/src/requests/api.py
@@ -82,6 +82,8 @@ def get(
     :param url: URL for the new :class:`Request` object.
     :param params: (optional) Dictionary, list of tuples or bytes to send
         in the query string for the :class:`Request`.
+    :param timeout: TODO
+    :type timeout: float | None
     :param \*\*kwargs: Optional arguments that ``request`` takes.
     :return: :class:`Response <Response>` object
     :rtype: requests.Response
diff --git a/src/requests/sessions.py b/src/requests/sessions.py
index 62b9d6d..1b6e30b 100644
--- a/src/requests/sessions.py
+++ b/src/requests/sessions.py
@@ -871,7 +871,12 @@ class Session(SessionRedirectMixin):
         """
         Returns the appropriate connection adapter for the given URL.
 
+        :param url: TODO
+        :type url: str
+        :param default: TODO
+        :type default: BaseAdapter | None
         :rtype: requests.adapters.BaseAdapter
+        :raises InvalidSchema: TODO
         """
         for prefix, adapter in self.adapters.items():
             if url.lower().startswith(prefix.lower()):

diff --git a/pvlib/irradiance.py b/pvlib/irradiance.py
index 2dd109b..0d5302d 100644
--- a/pvlib/irradiance.py
+++ b/pvlib/irradiance.py
@@ -227,6 +227,8 @@ def aoi(surface_tilt, surface_azimuth, solar_zenith, solar_azimuth,
         Solar zenith angle. See :term:`solar_zenith`. [°]
     solar_azimuth : numeric
         Solar azimuth angle. See :term:`solar_azimuth`. [°]
+    degrees
+        TODO
 
     Returns
     -------
@@ -253,10 +255,10 @@ def beam_component(surface_azimuth, surface_tilt, solar_zenith, solar_azimuth,
 
     Parameters
     ----------
-    surface_tilt : numeric
-        Panel tilt from horizontal. See :term:`surface_tilt`. [°]
     surface_azimuth : numeric
         Panel azimuth. See :term:`surface_azimuth`. [°]
+    surface_tilt : numeric
+        Panel tilt from horizontal. See :term:`surface_tilt`. [°]
     solar_zenith : numeric
         Solar zenith angle. See :term:`solar_zenith`. [°]
     solar_azimuth : numeric
```

## 3. Full mode against pydoclint 0.12.0 (unchanged upstream code)
pydoclint settings:
- `--style` matching each repo
- `--skip-checking-short-docstrings=True --check-arg-order=True --skip-checking-raises=False`
- `--arg-type-hints-in-docstring=False --check-return-types=False --allow-init-docstring=True`

Compared per (file, function, category). Categories:
- P: params missing/extra (DOC101-103 ↔ DD101/102)
- O: order (DOC104 ↔ DD103)
- R: Returns missing (DOC201 ↔ DD201)
- X: Returns extra (DOC202 ↔ DD202)
- E: Raises (DOC501 ↔ DD301)

| Repo (files) | pydoclint | docdrift | both | only pydoclint | only docdrift |
|--------------|-----------|----------|------|----------------|---------------|
| rich/rich (100) | 75 | 57 | 52 | 23 | 5 |
| requests/src/requests (19) | 49 | 42 | 41 | 8 | 1 |
| pvlib (67) | 105 | 81 | 63 | 42 | 18 |

**False positives: 0 found.** All 24 "only docdrift" findings were checked by hand.
- rich, 5:
  - parameters out of order in `json.from_data` (it also documents `default` twice),
    `progress.track`, `wrap_file` and `open`;
  - `Text.assemble` doesn't document `*parts` or `meta`.
- requests, 1: `Response.json` raises `RequestsJSONDecodeError`, an import alias of the documented
  `requests.exceptions.JSONDecodeError`. pydoclint flags this one too, under DOC503. It is the
  only debatable one.
- pvlib, 18:
  - 14 of them are functions where pydoclint gave up (DOC001, e.g. a "See also" title it can't
    parse);
  - the other 4 are real: wrong order in `get_acis_station_data` and `get_solcast_historic`, and
    raises not in Raises in `get_era5` (`Timeout`) and `get_pvgis_tmy` (`ValueError`).

Why pydoclint finds more, all by design here:
- `__init__` args documented in the class docstring (not checked in v0).
- pydoclint wants `**kwargs` with its stars (we accept `kwargs`).
- pydoclint misreads pvlib's `u0, u1 : float` and `Returns` underlines of another length as
  arguments. Those are pydoclint false positives.
- It flags DOC202 without an annotation (we only remove Returns when the function says `-> None`).

The comparison also caught 5 docdrift bugs before release, all fixed and covered by tests:
- a raise or return in a nested function was counted for the outer one;
- nested parentheses in a type;
- underlined NumPy titles other than the known ones;
- a NumPy name list wrapped over 2 lines;
- keyword args documented next to `**kwargs`.

### Fixer robustness
`docdrift fix` on the three whole packages fixed 52 + 36 + 78 = **166 docstrings** in 60 files:
- every file still parses;
- a second `check` is clean (the fix is idempotent);
- the only removed lines are entries that moved (reorders) or stale entries.

Two rename results are worth showing:
- rich's inverted `int (size):` became `size (int):`;
- `Box.get_row`'s `width` became `widths` with its description kept.

## 4. Live GitHub Action runs (14 Dec 2026)
Public fixture repo [ArvtekEarn/docdrift-action-test](https://github.com/ArvtekEarn/docdrift-action-test), branch
`drift`: `scale(points, factor)` became `scale(pts, factor, origin=...)` with `pts` documented but not `origin`;
`area` gained a kw-only `strict` and a `raise ValueError`.

- `uses: ArvtekEarn/docdrift@v0`, `mode: check`, `base: origin/main`, `fail-on-drift: true` on push: job red,
  2 annotations (`scale`: DD101 origin; `area`: DD101 strict + DD301 ValueError).
- Same with `mode: suggest` outside a pull request: falls back to the same 2 annotations, job green.
- Locally, `suggest --json` on that branch gives 1 one-click suggestion (`scale`, docstring inside the hunk) and
  1 diff comment (`area`, docstring outside the hunk).
- Review posting on a real pull request: pending (see the fixture repo's pull requests).
