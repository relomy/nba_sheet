# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0](https://github.com/relomy/nba_sheet/compare/nba_sheet-v0.0.1...nba_sheet-v0.1.0) (2026-04-06)


### Features

* add configurable lineup notification delta threshold ([aa17053](https://github.com/relomy/nba_sheet/commit/aa17053d84e9ea777e4ac0b4df4e4510ed5248fc))
* add configurable lineup notification delta threshold ([4b1a0b8](https://github.com/relomy/nba_sheet/commit/4b1a0b80e936c2c060e773b2ae99a9304730e7da))
* add constraint-change trigger and ignored player notifications ([8172c88](https://github.com/relomy/nba_sheet/commit/8172c8838f24651a325fab4b5faa996de1ebef65))
* add flabs disabled mode ([056c333](https://github.com/relomy/nba_sheet/commit/056c3337c4a7749e7e205e94935f1733a09e6cc0))
* add nba sheet domain helpers ([55616b4](https://github.com/relomy/nba_sheet/commit/55616b4384beb245d15040cd066784ec541738df))
* add nba sheet repository and service ([4e2101d](https://github.com/relomy/nba_sheet/commit/4e2101d18ac4dce82fddfb996e8185cddfc9fe3e))
* add tipoff times to discord full lineup table ([e17a0f2](https://github.com/relomy/nba_sheet/commit/e17a0f2bba38144947187e44e5d9b103aab16c67))
* add top lineup config settings ([540f4c4](https://github.com/relomy/nba_sheet/commit/540f4c4a493f1c85d0e80b318b70f39bf9d14223))
* add top-n notification formatting config settings ([ee592d2](https://github.com/relomy/nba_sheet/commit/ee592d2192f23dadee0f35b90e3b1b9df67af65e))
* add top-n optimizer progress logging ([0b5a133](https://github.com/relomy/nba_sheet/commit/0b5a133dddd18dea997e236e68b8162603db0a64))
* add top-n structure notification flow ([8872d50](https://github.com/relomy/nba_sheet/commit/8872d5090cde522d83793089701eab056eda5030))
* compact top-n notification rendering ([302bbcf](https://github.com/relomy/nba_sheet/commit/302bbcff2f78ea7f4e82a1848f52842d641b5ab7))
* improve etr top-n sheet readability ([d4495ae](https://github.com/relomy/nba_sheet/commit/d4495ae105f5dc80e082a63614510f837a0061f5))
* integrate etr top-n analysis into lineup pipeline ([4a9137a](https://github.com/relomy/nba_sheet/commit/4a9137aa9b06dcbb7b293d2f4421abfb03ca91b8))
* render etr top-n exposure block and clear stale sheet rows ([95ddff2](https://github.com/relomy/nba_sheet/commit/95ddff2b0f47acae852d336877ea9c398aab6a6f))
* send under-threshold lineup notifications with debug banner ([44450b0](https://github.com/relomy/nba_sheet/commit/44450b038d1168552cc6a067e1565a83081a4708))
* support disabling flabs config resolution ([0a5e885](https://github.com/relomy/nba_sheet/commit/0a5e8853a0245f451145b225c063be4d6972dc8d))
* support top-n lineup optimization with diversity constraints ([5db4746](https://github.com/relomy/nba_sheet/commit/5db4746e4a4a07901ea5fbc97a2e657e19ba21b9))
* thread top-n formatting options through notification pipeline ([c897ee5](https://github.com/relomy/nba_sheet/commit/c897ee57221f3488afa9ef1387271ee9606f386e))


### Bug Fixes

* accept UpdatedDate in flabs metadata ([8f5ec02](https://github.com/relomy/nba_sheet/commit/8f5ec0266362b4ff0515ccc5ccf340b4435d232a))
* exclude .ci from ruff checks in ci ([6b8f5d6](https://github.com/relomy/nba_sheet/commit/6b8f5d62b88b20f9b976003a624340d0293eaac7))
* exclude checked-out dfs-common source from lint scope ([f565092](https://github.com/relomy/nba_sheet/commit/f56509295297a60e5f7a1c13b1788413fb09565c))
* keep dfs-common checkout available for uv run steps ([9879d63](https://github.com/relomy/nba_sheet/commit/9879d63ebe65a249a33133161d3664ff0aaf8ebf))
* **lineup:** avoid mutating source lineup during output finalize ([f61da35](https://github.com/relomy/nba_sheet/commit/f61da358afec81d78248471f48bf8d00d660e01d))
* **notifications:** persist lineup state before topn send ([d2bc4c5](https://github.com/relomy/nba_sheet/commit/d2bc4c5b49fbccc23a8ea52211e7e1207b94b2e9))
* omit disabled flabs from notification header ([117a97d](https://github.com/relomy/nba_sheet/commit/117a97def14458d93a7e910f5b48bdb9d7d42f64))
* **pipeline:** resolve Top-N ETR exposure findings ([6b87eba](https://github.com/relomy/nba_sheet/commit/6b87eba6af87442a415a735baa651194590cff59))
* prevent phantom lineup diffs after unsent notification runs ([c85de3c](https://github.com/relomy/nba_sheet/commit/c85de3cad0301d56763ca227529ce1578284071f))
* re-export WebhookSender from main ([b8b2fd4](https://github.com/relomy/nba_sheet/commit/b8b2fd4c62af55bd01dcb129a28396e33279862d))
* require token for private dfs-common checkout ([3780db3](https://github.com/relomy/nba_sheet/commit/3780db34fb41d3c69d02f3bee0d516c52145ee9e))
* resolve required/ignored conflicts with ignored precedence ([a2fcfae](https://github.com/relomy/nba_sheet/commit/a2fcfae18103f4a8405e1d32fcf9dc1fa3ece68d))
* restore daily file logging ([a8f7e96](https://github.com/relomy/nba_sheet/commit/a8f7e96a48a9f147d7789bd4506de773643c1f7c))
* restore daily file logging ([51ca3a0](https://github.com/relomy/nba_sheet/commit/51ca3a0e62f8801efe3f7e1623936ef7f329891a))
* tolerate missing flabs metadata timestamps ([301c7c3](https://github.com/relomy/nba_sheet/commit/301c7c35c6a27119a68d55f5d7593006d724a589))
* **topn:** align mover columns in discord notification ([6d870f5](https://github.com/relomy/nba_sheet/commit/6d870f5bfce4d377cc675394f95005e24f8eec8b))
* treat flabs fallback timestamp as unchanged ([78e7b3e](https://github.com/relomy/nba_sheet/commit/78e7b3efd352b282dc77aab4a047b96d235f52f6))
* treat near-zero lineup deltas as zero for debug sends ([fb32e1f](https://github.com/relomy/nba_sheet/commit/fb32e1f23e1a10b113f49453f9e5f3e9ca87b6c2))
* use dfs-common repo slug in ci checkout ([82dd238](https://github.com/relomy/nba_sheet/commit/82dd2388eee64b925c5842d892bb53fa32c1b19c))


### Documentation

* add AGENTS.md guidance ([25054cd](https://github.com/relomy/nba_sheet/commit/25054cdce235e2d6c7723da839414fc347444b0c))
* add configuration and credentials doc ([5ef68ee](https://github.com/relomy/nba_sheet/commit/5ef68eee389736f7cd5dbfb914676ee64589b73c))
* add documentation inventory and plan ([f27752e](https://github.com/relomy/nba_sheet/commit/f27752e983996e2f5e5c39c00ae85580bd5fd696))
* add nba sheet service design ([efc8123](https://github.com/relomy/nba_sheet/commit/efc8123bd698a1ff2504fea549a8b178b5eab0e3))
* add nba sheet service plan ([8d4dceb](https://github.com/relomy/nba_sheet/commit/8d4dceb5b7427ab6abb407fa810d7b5d24e63bf4))
* add outputs and sheet layout doc ([9f26239](https://github.com/relomy/nba_sheet/commit/9f262396e9108851c8e090d4924873381b4da3aa))
* add repo overview and run instructions ([58a6a10](https://github.com/relomy/nba_sheet/commit/58a6a105a1ab8f920d642755af116bb35d0184de))
* add resolver docstring ([a561955](https://github.com/relomy/nba_sheet/commit/a56195512dc1e91d4968d94fd7b87c548906b2d0))
* add sheet service snippet ([6229955](https://github.com/relomy/nba_sheet/commit/6229955625bb271c84bcfa8aeeb3bf2ac69ea758))
* add started-player locking design ([862c670](https://github.com/relomy/nba_sheet/commit/862c670739932cec442263c605608820d79f4a8d))
* add typing to sheet helpers ([4eeed06](https://github.com/relomy/nba_sheet/commit/4eeed0604621b67cc80d3a140f0c99471f28c55a))
* **agents:** add commit message style section ([121150a](https://github.com/relomy/nba_sheet/commit/121150a937397a047f3fb434d41c6e04ac2321e3))
* **agents:** tighten repository instructions ([54a4e92](https://github.com/relomy/nba_sheet/commit/54a4e92fa8b9983cf690cf956a1fb2d5967bc877))
* align outputs and supporting files ([47f5c37](https://github.com/relomy/nba_sheet/commit/47f5c37880b5eed3e4be49092f4000964734a266))
* annotate service clients and pipeline ([2190c67](https://github.com/relomy/nba_sheet/commit/2190c67a90e67df3599d8928be67e031f7ad6cd2))
* **changelog:** add baseline changelog ([17c7250](https://github.com/relomy/nba_sheet/commit/17c7250f3ac8fc26c75a7ebf7b988eedd1d0bd20))
* clarify file and cookie helpers ([9679ee4](https://github.com/relomy/nba_sheet/commit/9679ee4a995a519a1f49656706a614d6112e0373))
* document flabs disable toggle ([42e9553](https://github.com/relomy/nba_sheet/commit/42e9553192e2252c716193885fb610dd41576c62))
* note dfs_common shared infrastructure ([9578000](https://github.com/relomy/nba_sheet/commit/957800004043b9a7dd3105bb39855a7060eb1f72))
* **readme:** refresh project usage guide ([90626c6](https://github.com/relomy/nba_sheet/commit/90626c6d3ce6a44e3e3f4be03f2ee122427377ad))
* remove plan doc ([af745dd](https://github.com/relomy/nba_sheet/commit/af745dd2472f3f664c3b093ff7f0448478552e2a))

## [Unreleased]

### Added
- Add top-n lineup optimization with diversity constraints and Discord notification output.
- Add configurable top lineup settings, delta-threshold notifications, and debug-banner sends.
- Add ETR top-n exposure analysis and sheet rendering support.
- Add optional FLabs integration, including a disabled mode and metadata-aware projection handling.
- Add tipoff schedule enrichment and started-player locking support in lineup flows.
- Add shared NBA sheet repository/service helpers and sheet-domain utilities.
- Add pipeline notifications for constraint changes and ignored-player updates.

### Changed
- Migrate the project to a `src/` package layout with Python 3.11 + `uv` tooling.
- Refactor orchestration into pipeline/service modules with tighter typed contracts.
- Improve Discord lineup rendering with compact formatting and better table alignment.
- Standardize projection-provider normalization and lineup comparison boundaries.
- Delegate Google Sheets and Discord wrappers to shared `dfs-common` infrastructure.
- Reduce noisy logging while improving optimizer/top-n progress visibility.

### Fixed
- Fix phantom lineup diffs after unsent notification runs.
- Fix top-n snapshot persistence ordering to avoid duplicate or stale alerts.
- Fix lineup output finalization to avoid mutating source lineup data.
- Fix near-zero lineup deltas so they are treated as unchanged in debug decisions.
- Fix FLabs metadata timestamp parsing and missing-timestamp fallback handling.
- Fix CI behavior for private `dfs-common` checkout, lint scope, and workflow setup.
- Fix suffix/name-matching and schedule edge cases in notification output.
