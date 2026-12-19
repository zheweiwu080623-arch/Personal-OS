# Commit / Push Path Manifest

Initial worktree status: 81 paths before this manifest/report were added. Original snapshot: 47 paths. Excluded: 2 generated browser outputs under `apps/outputs/`. All other initial paths are proposed for commit; this manifest is also proposed.

Classification: A original audit snapshot; B repair; C new tests; D reports; E synthetic evidence; F exclude. SHA-256 is current file content.

| Path | Git | Category | Original47 | SameAuditHash | Generated | Sensitive | Commit | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `apps/cairn/lib/collab-triggers.mjs` | M | B repair implementation | False | False | False | none detected | YES | `7cc5b1febdc346b511023a8981f31cb0f02158b8cba730f9d491d30ff4a50ff6` |
| `apps/cairn/lib/routes/learning.mjs` | M | A original snapshot | True | True | False | none detected | YES | `6835390c9b612247686d9d806c6c392ebf4e2da554255cfd7f93ad4e5ce278b2` |
| `apps/cairn/lib/routes/research.mjs` | M | B repair implementation | False | False | False | none detected | YES | `f9e6901f54fa9b39921b3d1b8e322770568471b4dbea3d89cb3b80321920cdc9` |
| `apps/cairn/lib/store.mjs` | M | B repair implementation | False | False | False | none detected | YES | `e903284adb81da37812a864c6855b33710d7eaaa992d4e7aadda75e201348e73` |
| `apps/cairn/lib/workspace/refs.mjs` | M | A original snapshot | True | True | False | none detected | YES | `64028366dfbd6cddc3b55393e273a22a1d679cb9faa3a2a7d87347be813e068a` |
| `apps/cairn/lib/workspace/snapshot.mjs` | M | B repair implementation | False | False | False | none detected | YES | `65163bcb57e448d04582f350bc34824fb4ae784e7615e02290cdbe8d4566ddcb` |
| `apps/cairn/modules/learning-hub/README.md` | M | A original snapshot | True | True | False | none detected | YES | `6ef0b1c525524e3c58cbcab8d26cdfced71e88faa77a384870f6c64b74d5cad1` |
| `apps/cairn/modules/learning-hub/learning-capture.js` | M | B repair implementation | False | False | False | none detected | YES | `e7b4fc2708b40a59b94a40393bfc466aeeea6564071a4c0b16f9a9194f2094ae` |
| `apps/cairn/modules/learning-hub/learning-portfolio.js` | M | B repair implementation | False | False | False | none detected | YES | `1fb62bf9d14ae6c8d925bbf1b9fc64cc748a6b77dace8391f688351f0de3c2c2` |
| `apps/cairn/modules/learning-hub/module.json` | M | A original snapshot | True | True | False | none detected | YES | `629c490a4a3e96a202bdbc41e4f25fed51dd912b06a064d085efa757e17e3819` |
| `apps/cairn/modules/learning-hub/view.js` | M | A baseline + B repair | True | False | False | none detected | YES | `d71d266ea84dbc898a855616e29493015da91b5cd200552ba9129234b48dc1cd` |
| `apps/cairn/modules/workspace-hub/home-view.js` | M | A original snapshot | True | True | False | none detected | YES | `28ab10bb4b264e1032af5f85a5a23ea0b8c77f85c4922568f0eb4c16264c7181` |
| `apps/cairn/modules/workspace-hub/index.js` | M | A original snapshot | True | True | False | none detected | YES | `a7b7d3d5ee5b5fc768242af73bff40493a0579fcd60a57d05dd99a340c674201` |
| `apps/cairn/modules/workspace-hub/projects-view.js` | M | A original snapshot | True | True | False | none detected | YES | `8d631e7729377d4623cf16a38fa017e8797efed969b0256ee54fcc34494d7634` |
| `apps/cairn/public/app.js` | M | A baseline + B repair | True | False | False | none detected | YES | `ce42be112d0255e51e24c011128f78a77184809041a3739afc673774eb8d29b5` |
| `apps/cairn/public/data/create-repositories.js` | M | A original snapshot | True | True | False | none detected | YES | `05033fa2ba5533132696732b44f525fa96752ceb7c55dc0dc857bb688a87e489` |
| `apps/cairn/public/index.html` | M | A original snapshot | True | True | False | none detected | YES | `e4aaa7012a00ec1be1074f1f719d0377c9fb8b9d677c01eb5a72b65331cf46cb` |
| `apps/cairn/public/platform/context.js` | M | A original snapshot | True | True | False | none detected | YES | `eb3257c0edec9d8e394f4987f36fcdf82c3fffc984d4701c9ba5046bdd4741c1` |
| `apps/cairn/public/platform/refs.js` | M | A original snapshot | True | True | False | none detected | YES | `de529fcad81731c2f450c2f0ffa0dde145cce564b7e408c3f5a24a9e4d76e9a7` |
| `apps/cairn/public/platform/route-codec.js` | M | A original snapshot | True | True | False | none detected | YES | `ef22ff30f0c1dc5427fad3e6b5ac97662a9fde533f059e3c631d398de8632440` |
| `apps/cairn/public/platform/router.js` | M | A original snapshot | True | True | False | none detected | YES | `fa61e326102b7ba55b1f1e83f6c360cd3e936882df5bfd5a28d382d24efc16fb` |
| `apps/cairn/public/shell/primary-navigation.js` | M | A original snapshot | True | True | False | none detected | YES | `c3be4cb511e377f3bc0973df9524f707abed00f04fc8c770117c0700d0b3f40f` |
| `apps/cairn/public/shell/workbench-shell.js` | M | A original snapshot | True | True | False | none detected | YES | `f8e9bfaeee04f53abee8bd6d70be88dc983ee0ded0acc41279cd781dbbd66809` |
| `apps/cairn/public/task-first-landing.js` | M | A baseline + B repair | True | False | False | none detected | YES | `3fd03ef4db3079eeda693d1bb847d2e7862cb019e2346b4c04f3ba7cb66bb84e` |
| `apps/cairn/public/workbench.css` | M | A original snapshot | True | True | False | none detected | YES | `04d6014a7d28fb9a0afd78c78754e1604031f416773ae5df3f46e5230fe71f7f` |
| `apps/cairn/public/workbench.html` | M | A original snapshot | True | True | False | none detected | YES | `08c9d53fa8c2289df7902490ce95b7b5a4140f85396015178fcbd9d0dadb51c9` |
| `apps/cairn/server.mjs` | M | B repair implementation | False | False | False | none detected | YES | `ab4f3368860c29fe67f2d86fbaeccfc53d050d3aa1d45b764cd127eb1fe9bbbf` |
| `apps/cairn/tests/day2-browser-acceptance.mjs` | M | A original snapshot | True | True | False | none detected | YES | `6a8d2497917ebe7ee7e9a5aac3d449d47bf18e70e2fd3bd67c1158c5037fa613` |
| `apps/cairn/tests/day4-browser-acceptance.mjs` | M | A original snapshot | True | True | False | none detected | YES | `f2d555fd150e01352b65d67a5cb355e1e8b68b83e8b860fb4c084dbc8e346721` |
| `apps/cairn/tests/g1b-auto-builder-browser.mjs` | M | A original snapshot | True | True | False | none detected | YES | `be27eb7036d1d188e390553ee3e859ca126d7dc515c89434a3bc726a088f9b45` |
| `apps/cairn/tests/g1b-render-real-demo.mjs` | M | A original snapshot | True | True | False | none detected | YES | `09c771cb4b9c56470fbc6537fe5073961875d67d4c1b77449d5927b04195804e` |
| `apps/cairn/tests/g1d-render-live.mjs` | M | A original snapshot | True | True | False | none detected | YES | `7dab885c39be7eb2a12ce8a85a17deef0cbac5f97b00fa7e5223b4c5678ed5db` |
| `apps/cairn/tests/g2r0-research-browser.mjs` | M | A original snapshot | True | True | False | none detected | YES | `e0738af2631766e8cf03bbfc09d18553aa94492333b71352ebbd107d045acef9` |
| `apps/cairn/tests/g2r1-research-browser.mjs` | M | A original snapshot | True | True | False | none detected | YES | `8728d8d370365a1514ea7dd64c50fdd6106ccf6710eaa9e20ae0eccdd7040172` |
| `apps/cairn/tests/g2r2-research-browser.mjs` | M | A original snapshot | True | True | False | none detected | YES | `50b11d078b101dfffacb13b80f6fe44265bf582f4ae5b899fb6cbd78d9859cd6` |
| `apps/cairn/tests/g2r3-g1h-operational-readiness-browser.mjs` | M | A original snapshot | True | True | False | none detected | YES | `10c3fc25047aa98705686ce58a8a269c3b94f9723b74cd2155d4ec9fac3b356a` |
| `apps/cairn/tests/learning-fusion-browser.mjs` | M | A original snapshot | True | True | False | none detected | YES | `2448d8252e848ef69a2eed65e7ef567f5af538763a46cfe5cc27957e5901b07a` |
| `apps/cairn/tests/project-task-workbench-browser.mjs` | M | A original snapshot | True | True | False | none detected | YES | `03189a37250ef94a2849a9b11df2008c8a8b112ac11e6236c93713968bb91946` |
| `apps/cairn/tests/task-first-landing-browser.mjs` | M | A original snapshot | True | True | False | none detected | YES | `91fbb1a50cfa1cee9bb373323ecbdf39e775e8363d784fd8949fd73904ca8be1` |
| `apps/cairn/tests/today-priority-browser.mjs` | M | A original snapshot | True | True | False | none detected | YES | `b02d0bdb91f24d928be03b7358ee1101d21ab2b1e9b8b53f14a128637e4b069a` |
| `apps/cairn/tests/workbench-platform.test.mjs` | M | A original snapshot | True | True | False | none detected | YES | `93fe4efd45a09d6ff2f5f9663b3101946acbac9b056c091e6d522eb535c74264` |
| `systems/university-os/contracts/learning_activity.v1.schema.json` | M | B repair implementation | False | False | False | none detected | YES | `8ce9f04b27a2e899603943382782cb04df55b897f6c180efdee7e64d88926679` |
| `systems/university-os/contracts/learning_workspace.v1.schema.json` | M | A original snapshot | True | True | False | none detected | YES | `d0a7d6b3b426d7b7ab627508a75e82fffdb4494f6724e679aa42fdd1a97893b8` |
| `systems/university-os/university_os/cli.py` | M | A original snapshot | True | True | False | none detected | YES | `b0b4cdf2600b6e9ebc1181ccda2ecddf84fefe41b14d28fa535b9b2f7712121b` |
| `systems/university-os/university_os/learning.py` | M | A original snapshot | True | True | False | none detected | YES | `41d00564e72b9fff157bc33fc3cd887dd42728eddafd87ad0d021d1f6086b8b1` |
| `systems/university-os/university_os/learning_daily.py` | M | B repair implementation | False | False | False | none detected | YES | `d81c1ece9636bc1a2aa056c1ee43c14b1aac64c53d176c7442d0183f31f98e42` |
| `systems/university-os/university_os/learning_materials.py` | M | B repair implementation | False | False | False | none detected | YES | `5191af1541aff9867e39c4a6c6657e3f0f7a45ddbfc46b0c1705a7d3826afb1c` |
| `systems/university-os/university_os/learning_portfolio.py` | M | B repair implementation | False | False | False | none detected | YES | `b68ebb2ac000145a06edac6ba3aa3e0a0fd847f8934553d8ded9c0e7caa3e3ba` |
| `apps/cairn/modules/learning-hub/learning-winter.css` | ?? | A original snapshot | True | True | False | none detected | YES | `392fd7fa6f95d14c11686f6f2a8b734e9161bb19a3a08b646f2c9ff46ec3b3eb` |
| `apps/cairn/modules/learning-hub/learning-winter.js` | ?? | A baseline + B repair | True | False | False | none detected | YES | `9222cd7128245ee9026347a9646de7a26fbee92b68ec946bbba526d321bc537c` |
| `apps/cairn/public/data/hierarchy-repository.js` | ?? | A original snapshot | True | True | False | none detected | YES | `8815ab11a26d4aa695edb30f158c959fc16b23d8e37d0a3029c6ceb0a122bf35` |
| `apps/cairn/public/platform/project-catalog.js` | ?? | A original snapshot | True | True | False | none detected | YES | `c280e823efe4fa2fd85c7e699e5ade19996b4b43c349eb4f85f2844ab1564a11` |
| `apps/cairn/tests/intake-closure-integrity.test.mjs` | ?? | C regression tests | False | False | False | none detected | YES | `ab61b49b6adf4f7d45d8daf899a73ef9a0f6ec122aaffe3a1e8e35aec618d39c` |
| `apps/cairn/tests/winter-preparation-browser.mjs` | ?? | A original snapshot | True | True | False | none detected | YES | `ce2e6f9281440240bb4df1814f1dae3ea4dc0b23047091ab407e7918360b0e8b` |
| `apps/cairn/tests/winter-preparation.test.mjs` | ?? | A original snapshot | True | True | False | none detected | YES | `5102b746408c4275c5ad037ce9a973d703e63c5baf533a3d496f050e0b571b68` |
| `apps/outputs/POS-CAIRN-LEARNING-FUSION-2026-11-19/browser-results.json` | ?? | F exclude | False | False | False | unreviewed generated browser output | NO - generated test output | `b00b0b9f1830354dc6dc6d0184c2eebfc9c9a20b4ec398a4aca4fe4450a2efe0` |
| `apps/outputs/POS-G2-R3-G1-H-2026-11-23/G2R3_G1H_BROWSER_RESULTS.json` | ?? | F exclude | False | False | False | unreviewed generated browser output | NO - generated test output | `c4a796e4644dd6a6cf0320f97bcc13d420b7da85a431436966a6874359ba0403` |
| `systems/university-os/contracts/learning_winter_preparation.v1.schema.json` | ?? | A original snapshot | True | True | False | none detected | YES | `9345aa04ab9adb6860292c8deb2ee08ec979421d778e2d586410ee8201ad43dc` |
| `systems/university-os/tests/test_intake_closure_integrity.py` | ?? | B repair implementation | False | False | False | none detected | YES | `7a25f914c06d77121c8a53f5799f588e87054541d72a60c76f563d8ac26d6b0d` |
| `systems/university-os/tests/test_winter_preparation.py` | ?? | A original snapshot | True | True | False | none detected | YES | `1dbcdd7a458f7ef61a4fe44129a08601f94a583c2704d9f5c53110659e05a0e0` |
| `systems/university-os/university_os/winter_preparation.py` | ?? | A original snapshot | True | True | False | none detected | YES | `f69c72f37df4625123e485e95d2f7ab7151450e965bd6d8e8aa03d26ec09f085` |
| `systems/university-os/university_os/winter_preparation_curriculum.v1.json` | ?? | A original snapshot | True | True | False | none detected | YES | `6ffcdeae4f534b5a9e587d6297c30d54a2f81f01b87bc75766dc281d98ef1896` |
| `work/reports/intake-closure-baseline.md` | ?? | D reports | False | False | True | none detected | YES | `0ee7a2886fab24d9ced93679ac8cf8647a8b6cd8993a10fd62c2e952dc6f8e5c` |
| `work/reports/intake-closure-evidence/01-notifications-local-drop.png` | ?? | E synthetic evidence | False | False | True | none detected | YES | `b1f2ceda41b7e4280fe1b1f1f347afa5ce76b0636f5d384325f995a2fe9e9613` |
| `work/reports/intake-closure-evidence/02-project-catalog.png` | ?? | E synthetic evidence | False | False | True | none detected | YES | `b12359e516851d96b39ed384667afe1dec38c3a244fcc73975cf85cf44e5a3bc` |
| `work/reports/intake-closure-evidence/03-inbox-intent.png` | ?? | E synthetic evidence | False | False | True | none detected | YES | `8f6f1baf23961c30aba1c4712cd1f4124a3d1206d676225eac081d3b0c7902b8` |
| `work/reports/intake-closure-evidence/04-classic-native-task.png` | ?? | E synthetic evidence | False | False | True | none detected | YES | `9bf667ec581c3d2238a4b881ff7cd751a86c15903612a97b0b60b80e2934bf38` |
| `work/reports/intake-closure-evidence/05-calendar-updated-single.png` | ?? | E synthetic evidence | False | False | True | none detected | YES | `ff47a3c2d5a8c35d02316a265d3a234ed0a6bafde56a813096b69f45eca4479b` |
| `work/reports/intake-closure-evidence/06-learning-materials-reachable.png` | ?? | E synthetic evidence | False | False | True | none detected | YES | `80607665b09ef88aee0647cec04e601b8e79f032816297963a975677e2fa6538` |
| `work/reports/intake-closure-evidence/06b-learning-assessment-inbox.png` | ?? | E synthetic evidence | False | False | True | none detected | YES | `0114b8b72704223ddca9b82521b0885fe3f50bcaf16609cebaf31f552ef13b4d` |
| `work/reports/intake-closure-evidence/07-research-literature-reachable.png` | ?? | E synthetic evidence | False | False | True | none detected | YES | `b35cadc8d2f56513d27a0f9b741a6bbab958e4cc9440e7637e1c6dbd3e413d02` |
| `work/reports/intake-closure-evidence/07b-research-claims-reachable.png` | ?? | E synthetic evidence | False | False | True | none detected | YES | `f0db05533a7b68eaa6b077500d330dacf966d822faf64ae7303bea35899b3102` |
| `work/reports/intake-closure-evidence/08-owner-record-trace.png` | ?? | E synthetic evidence | False | False | True | none detected | YES | `3b55c568f283ad34db780c8acbd9ce8bd7b6bf10dff036951422285dd8b2bb8c` |
| `work/reports/intake-closure-evidence/run-closure-acceptance.mjs` | ?? | E synthetic evidence | False | False | True | none detected | YES | `bfcca7cca0500c72dbbab8918b0ade09dfde5b11f03fc9972230b2ff8ec757fc` |
| `work/reports/intake-closure-evidence/run-result.json` | ?? | E synthetic evidence | False | False | True | none detected | YES | `2370df4463a4a39f2cff902b9e3efa67aaf021347b7b8e2b977fa0b24b025a39` |
| `work/reports/intake-closure-gaps-and-risks.md` | ?? | D reports | False | False | True | none detected | YES | `09f48e61e1d2dd90fb29573ccd71c9edceeba7ceada5a031a0b9e15591423416` |
| `work/reports/intake-closure-snapshot.md` | ?? | D reports | False | False | True | none detected | YES | `60393f1ae36f73f1c4ef52fd35b3f0e47ca234b436cded27ba7ee389458ea55f` |
| `work/reports/intake-closure-test-report.md` | ?? | D reports | False | False | True | none detected | YES | `2bda5864259082d4275a5b0bce4bd54f636df6a0a2e974cd74627689946dd67b` |
| `work/reports/intake-integrity-root-cause-and-fixes.md` | ?? | D reports | False | False | True | none detected | YES | `f649328b6043a81ff5ab0444a47041773c4d0aceac884864a83e306f7f6ce315` |
| `work/reports/learning-research-ui-reachability.md` | ?? | D reports | False | False | True | none detected | YES | `64e25d4656832344f86901fb7fc1f3f83ecabdf004b3c4224ee111ae539eba27` |
| `work/reports/runtime-3210-provenance-and-diff.md` | ?? | D reports | False | False | True | none detected | YES | `8946d0cb8118bcf5242e36ac4dc5ba5d9ea68c70a1731ece18446816c8c499d3` |

Evidence decision: PNGs and `run-result.json` are synthetic (`AUDIT-SYNTHETIC` / `AUDIT`), no credentials or personal records. `apps/outputs` are excluded, left in place. Secret scan: no real credential hit; the single regex hit in the test report was the literal substring `task-first` and was a false positive. No file over 2 MiB is staged; generated browser caches are ignored/untracked outside manifest and remain untouched.
