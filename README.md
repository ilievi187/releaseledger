# ReleaseLedger

A small, offline command-line tool to record a build's SHA-256 checksums alongside its exact source commit, reported test result, and optional release URL. Requires Python 3.9+; no packages or network access needed.

## Quick start

From the repository root, verify the included synthetic artifact:

```sh
python3 releaseledger.py verify examples/demo.ledger.json --directory examples
```

Record your own build, then recheck the files (for example after copying the release bundle):

```sh
python3 releaseledger.py record --directory dist --commit "$(git rev-parse HEAD)" \
  --tests passed --output build.ledger.json myapp.tar.gz
python3 releaseledger.py verify build.ledger.json --directory dist --commit "$(git rev-parse HEAD)"
```

`record` accepts multiple filenames, relative to `--directory`. Use `--tests passed`, `failed` or `not-run`. `--release-url` stores an optional HTTPS link but never fetches it. Without `--output`, the manifest is written to standard output; an explicit output file is created only if it does not already exist. `verify` does not write anything.

Exit status: **0** for a successful record or a match, **1** for missing/mismatching files or an unexpected commit during verification, **2** for invalid input or a manifest I/O error.

The tool records the test status you supply; it does not run tests, prove provenance, sign releases, or decide whether to publish. Verification assumes the manifest itself comes from a trusted source. Use it with stable build outputs after the build has finished. Manifest artifact names are plain filenames, not nested paths or symlinks.

```sh
python3 -m unittest discover -s tests -v
```

## Support

If this project saves you time, you can [buy me a coffee](https://buymeacoffee.com/aurorauap) to support its development.

## License

[MIT](LICENSE).
