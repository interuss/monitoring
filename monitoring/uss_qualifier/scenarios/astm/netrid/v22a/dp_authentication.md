# ASTM F3411-22a display provider authentication test scenario

This optional scenario measures the credentials the Display Provider actually sends to a controlled Service Provider. Run it in an isolated area with a dedicated mock_uss and a single observer. Other clients polling the same mock_uss would make attribution ambiguous. A deployment that serves observations entirely from a cache needs a fresh test area and flight.

## Resources

### flights_data

A [flight data resource](../../../../resources/netrid/flight_data_resources.py) with a nominal flight whose first position and flight details are available together.

### mock_sp

A [service provider injection resource](../../../../resources/netrid/service_providers.py) containing just the mock_uss below.

### mock_uss

A [mock_uss](../../../../resources/interuss/mock_uss/client.py) with F3411-22a RID SP, interaction logging, a trusted token verification key and the expected audience configured.

### observers

An [observer resource](../../../../resources/netrid/observers.py) containing one Display Provider under test.

### uss_identification

[Participant identification](../../../../resources/interuss/uss_identification.py) with an explicit, unique access token issuer and subject pair for the observer.

## Display provider requests test case

### [Injection test step](./fragments/flight_injection.md)

### Observe flight test step

Wait for the first position, then ask the observer for a small view and for details using the observer's own flight identifier.

#### [Get mock_uss clock](../../../interuss/mock_uss/get_clock.md)

#### 🛑 Observation succeeds check

The observer must return the single flight and its details for the test to proceed, per **[interuss.automated_testing.rid.observation.ObservationSuccess](../../../../requirements/interuss/automated_testing/rid/observation.md)**.

### Inspect received requests test step

#### [Get mock_uss interactions](../../../interuss/mock_uss/get_mock_uss_interactions.md)

#### ⚠️ Authenticated flight search check

For **[astm.f3411.v22a.NET0210](../../../../requirements/astm/f3411/v22a.md)**, the receiver must have authenticated every search in the observation window as the specific Display Provider and served the injected flight. The receiver checks the signature, audience, expiration and display scope before recording the issuer and subject.

#### ⚠️ Authenticated flight details check

For **[astm.f3411.v22a.NET0210](../../../../requirements/astm/f3411/v22a.md)**, require the same authenticated identity on every details request and a successful result for the injected flight. Missing requests cannot establish authentication.

## Cleanup

### ⚠️ Successful test deletion check

The mock Service Provider should remove the test per **[interuss.automated_testing.rid.injection.DeleteTestSuccess](../../../../requirements/interuss/automated_testing/rid/injection.md)**.
