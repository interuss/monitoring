## Metrics

Defined metrics are documented below.

### Spacetime volume

The spacetime size of a particular operational intent version is the size of the union of the 4D volumes.  One way to aggregate the spacetime sizes of each operational intent version into a single spacetime size for the operational intent is to weight each version by how long it is active for, as a fraction of total time the operational intent is applicable.  In this method, the operational intent is applicable from the first observed sharing through the latest scheduled volume end, so cancellation removes the remaining planned spacetime and preserves the time already elapsed.  If a revision has conflicting detail observations, an error is generated indicating this condition.

### Flight duration

Users specify how takeoff and landing times should be determined.  Telemetry methods use measurement timestamps from logged positions and successful telemetry responses. For inferences from volumes, the first volume is the one with the earliest start and the last is the one with the latest end.  With `exclusive` enabled, the fraction is applied
to the remaining duration after subtracting all overlapping time spans.

### Spacetime bubble

The spacetime bubble metric estimates the size of a "bubble" that travels with the aircraft by computing the total spacetime volume taken by the operational intent (described above) and dividing that by the total flight time of the aircraft within that operational intent.  For many flights, this bubble size is estimated by computing the total spacetime taken by all operational intents and dividing that by the total flight time of all aircraft within those operational intents.
