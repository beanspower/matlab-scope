# FastScope waveform format (v1)

A run is one directory with an UTF-8 JSON manifest, e.g.:

```json
{"version":1,"groups":[{"file":"group0.bin","names":["Vds","Id"]},{"file":"group1.bin","names":["Gate"]}]}
```

Each group is a binary file of little-endian IEEE754 float64 records, row-major: time in seconds, then values in the listed order. A group may carry a vector (Mux) or one or more values sharing its timestamp. A group has nondecreasing time; duplicate timestamps can represent discontinuities. Separate groups can have independent sample rates. Values retain double precision including NaN/Inf. The collector must reject or explicitly mark unsupported inputs rather than silently change the waveform.

The manifest precedes data; append-only files are read only to the last complete record. A reader must handle a missing/empty group file while the collector starts, and an incomplete trailing record. A new run creates a new directory instead of truncating an existing run. `done` indicates a successfully closed run; absence is not evidence of complete data. GUI decimation affects display only, never the acquisition or exact measurement. Timestamped measurement uses original recorded samples; integration refers to the declared continuous interpolation. Digital-state intervals may require separate treatment. Readers do not modify source files.

For an abrupt stop, partial rows are ignored. On I/O failure the collector must report the error and not imply the run was completed. Live display is bounded and may skip display refreshes but must not silently discard recorded samples. No network service, third-party license, or user's local computer is required to develop/test the source here.
