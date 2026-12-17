# Distribution notices

`notices.py` enumerates the locked non-development dependency graph and fails if a license is missing. This includes transitive/peer runtime dependencies. It excludes development-only platform binaries, so Windows and Ubuntu produce the same notice file. Build tools retain their licenses in installed `node_modules` and are not shipped with the Python runtime.

Three packages omit license files in their published archives. Arco Design Vue 2.57.0 and Vue devtools API 6.6.4 use the original MIT files from the exact upstream tags:

- https://github.com/arco-design/arco-design-vue/blob/2.57.0/LICENSE
- https://github.com/vuejs/devtools-v6/blob/v6.6.4/LICENSE

number-precision 1.6.0 declares MIT in its published metadata and [exact-tag README](https://github.com/nefe/number-precision/blob/1.6.0/README.md), but its archive and tag contain no standalone LICENSE. Its fallback records that provenance and published author attribution, followed by the standard MIT terms. License texts and public authorship are preserved as distribution notices.
