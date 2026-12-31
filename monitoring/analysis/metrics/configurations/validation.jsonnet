{
  metrics: [
    {
      name: "SpacetimeBubble",
      definition: {
        spacetime_bubble: {
          takeoff_determination: {
            first_of: [
              {
                first_climb: {
                  max_ground_altitude_gain_m: 2,
                },
              },
              {
                fraction_of_first_volume: {
                  fraction: 1,
                },
              },
            ],
          },
          landing_determination: {
            first_of: [
              {
                last_descent: {
                  max_ground_altitude_loss_m: 2,
                },
              },
              {
                fraction_of_last_volume: {
                  fraction: 0,
                }
              },
            ],
          },
          temporal_aggregation: {
            by_fraction_of_entire_lifecycle: {},
          },
        },
      },
    },
    {
      name: "SpacetimeVolume",
      definition: {
        spacetime_volume: {
          temporal_aggregation: {
            by_fraction_of_entire_lifecycle: {},
          },
        },
      },
    },
    {
      name: "FlightDuration",
      definition: {
        flight_duration: {
          takeoff_determination: {
            first_of: [
              {
                first_climb: {
                  max_ground_altitude_gain_m: 2,
                },
              },
              {
                fraction_of_first_volume: {
                  fraction: 1,
                },
              },
            ],
          },
          landing_determination: {
            first_of: [
              {
                last_descent: {
                  max_ground_altitude_loss_m: 2,
                },
              },
              {
                fraction_of_last_volume: {
                  fraction: 0,
                }
              },
            ],
          },
        },
      },
    },
  ],
  subsets: [
    {
      name: "Missing USS",
      applicability_expr: "op_intent_manager == 'doesnotexist'",
    },
  ],
  subsets_generation: [
    // Generate a flights subset for each USS
    {
      applicability_elements_expr: "op_intent_managers",
      name_expr: "f'USS {e}'",
      applicability_expr_expr: "f'op_intent_manager == {e!r}'",
    },

    // Generate a flights subset for each individual flight
    {
      applicability_elements_expr: "op_intent_ids",
      name_expr: "f'OI {e}'",
      applicability_expr_expr: "f'op_intent_id == {e!r}'",
    },
  ],
}
