/* Brings up a local single-node raft DSS (DB_TYPE=raft), then twice inserts 100k SCD operational intent references
 * spread over 1000 S2 cells in 100 batches of 1k and deletes them all in 100 batches of 1k,
 * sampling the DSS container memory, CPU, block I/O and allocated raft disk space, then tears it down.
 */

local inserter = 'OIR inserter';
local container = 'dss';
local local_dss_env = { NUM_USS: '1', NUM_NODES: '1', DB_TYPE: 'raft' };
local MiB = 1048576;
local disk_paths = ['/raftdata', '/raftdata/scd', '/raftdata/scd/wal', '/raftdata/scd/snap'];

local smoothing_window = 10;

local line(label, xy, scale, at_rest=false, smooth=false) = {
  type: 'Line',
  label_expr: '"%s"' % label,
  evaluation_context: [{ name: 'xy', value: xy }],
  x_data_expr: 'xy[0]',
  y_data_expr:
    local values = '[v / %s for v in xy[1]]' % scale;
    if smooth then 'moving_average(%s, %d)' % [values, smoothing_window] else values,
  kwargs: if at_rest then { marker: 'o', markersize: 3 } else {},
};

local resource = function(field) 'resource_values(scenario, "%s", "%s")' % [container, field];
local rate = function(field) 'resource_rates(scenario, "%s", "%s")' % [container, field];

{
  resources: {
    resource_declarations: {
      utm_auth: {
        resource_type: 'resources.communications.AuthAdapterResource',
        specification: {
          auth_spec: 'DummyOAuth(http://localhost:8085/token,benchmarker)',
          scopes_authorized: ['utm.strategic_coordination'],
        },
      },
      scd_dss: {
        resource_type: 'resources.astm.f3548.v21.DSSInstancesResource',
        dependencies: { auth_adapter: 'utm_auth' },
        specification: {
          dss_instances: [
            { participant_id: 'uss1_dss1', base_url: 'http://localhost:8001' },
          ],
        },
      },
    },
  },

  actions: [
    {
      name: 'Bring up DSS',
      run_command: {
        path: '$REPO_ROOT',
        command: 'make start-locally',
        env: local_dss_env,
      },
    },
    {
      name: 'Tear down DSS',
      run_command: {
        path: '$REPO_ROOT',
        command: 'make clean-locally',
        env: local_dss_env,
      },
    },
  ],

  setup_actions: ['Bring up DSS'],
  teardown_actions: ['Tear down DSS'],

  user_types: [
    {
      name: inserter,
      op_intent_inserter: {
        dss_pool: ['scd_dss'],
        origin: { lat: 46.0, lng: 7.0 },
        s2_level: 13,
        s2_cells: 1000,
        footprint_deg: 0.0001,
        altitude_base_m: 0,
        altitude_step_m: 0.01,
        start_after: '1d',
        duration: '30d',
        max_attempts: 10,
        retry_delay: '1s',
      },
    },
  ],

  loads: [
    {
      name: 'Insert 100k',
      entity_batches: {
        user_type: inserter,
        users: 100,
        batch_size: 1000,
        batches: 100,
        delete_all: true,
        cycles: 2,
        settle: '2s',
        random_seed: 1234,
        resource_sampling: {
          compose_project: 'local_infra_1-1',
          compose_services: [container],
          period: '1s',
          disk_path: '/raftdata',
          disk_depth: 2,
        },
      },
    },
  ],

  scenarios: [
    { name: '2 x (insert 100k OIRs, delete 100k OIRs)', load: 'Insert 100k' },
  ],

  artifacts: [
    { raw_report: { name: 'report' } },
    {
      matplotlib_figure: {
        name: 'resources',
        title: 'DSS raft store, SCD operational intent references (OIR): 2 x (100k creates, 100k deletes)',
        subfigures: [
          {
            render_expr: 'len(report.report.scenarios) > 0',
            evaluation_context: [{ name: 'scenario', value: 'report.report.scenarios[0]' }],
            n_subplot_rows: 4,
            n_subplot_cols: 2,
            subplots: [
              {
                title: 'Memory',
                x_axis: { label: 'OIR operations (creates + deletes)' },
                y_axis: { label: 'MiB', min_value: 0 },
                xy_plots: [
                  line('anon', resource('memory_anon_bytes'), MiB),
                  line('file', resource('memory_file_bytes'), MiB),
                  line('usage', resource('memory_usage_bytes'), MiB),
                ],
                legend: { location: 'upper left', font_size: 'x-small' },
              },
              {
                title: 'Memory per stored OIR (change at rest between batches / change of stored OIRs)',
                x_axis: { label: 'OIR operations (creates + deletes)' },
                y_axis: { label: 'KiB per OIR' },
                xy_plots: [
                  {
                    type: 'Line',
                    label_expr: '"anon, moving median (%d batches)"' % smoothing_window,
                    evaluation_context: [{ name: 'xy', value: 'resource_per_stored(scenario, "%s", "memory_anon_bytes")' % container }],
                    x_data_expr: 'xy[0]',
                    y_data_expr: 'moving_median([v / 1024 for v in xy[1]], %d)' % smoothing_window,
                  },
                ],
                legend: { location: 'upper left', font_size: 'x-small' },
              },
              {
                title: 'CPU',
                x_axis: { label: 'OIR operations (creates + deletes)' },
                y_axis: { label: 'Cores', min_value: 0 },
                xy_plots: [line('CPU', rate('cpu_usage_ns'), 1e9)],
              },
              {
                title: 'Allocated disk (du)',
                x_axis: { label: 'OIR operations (creates + deletes)' },
                y_axis: { label: 'MiB', min_value: 0 },
                xy_plots: [
                  line(path, 'disk_values(scenario, "%s", "%s")' % [container, path], MiB, true)
                  for path in disk_paths
                ],
                legend: { location: 'upper left', font_size: 'x-small' },
              },
              {
                title: 'Throughput per batch',
                x_axis: { label: 'OIR operations (creates + deletes)' },
                y_axis: { label: 'Operations/s', min_value: 0 },
                xy_plots: [
                  {
                    type: 'Line',
                    evaluation_context: [{ name: 'xy', value: 'step_throughputs(scenario)' }],
                    x_data_expr: 'xy[0]',
                    y_data_expr: 'xy[1]',
                    kwargs: { marker: 'o', markersize: 3 },
                  },
                ],
              },
              {
                title: 'Disk read (moving average over %d samples)' % smoothing_window,
                x_axis: { label: 'OIR operations (creates + deletes)' },
                y_axis: { label: 'MiB/s', min_value: 0 },
                xy_plots: [line('read', rate('io_read_bytes'), MiB, smooth=true)],
              },
              {
                title: 'Disk write (moving average over %d samples)' % smoothing_window,
                x_axis: { label: 'OIR operations (creates + deletes)' },
                y_axis: { label: 'MiB/s', min_value: 0 },
                xy_plots: [line('write', rate('io_write_bytes'), MiB, smooth=true)],
              },
              {
                title: 'Memory at rest vs stored OIRs',
                evaluation_context: [
                  { name: 'inserts', value: 'resource_vs_stored(scenario, "%s", "memory_anon_bytes", True)' % container },
                  { name: 'deletes', value: 'resource_vs_stored(scenario, "%s", "memory_anon_bytes", False)' % container },
                  { name: 'fit', value: 'linear_fit(inserts[0], inserts[1])' },
                ],
                x_axis: { label: 'Stored OIRs' },
                y_axis: { label: 'anon MiB', min_value: 0 },
                xy_plots: [
                  {
                    type: 'Scatter',
                    label_expr: '"after insert batches"',
                    x_data_expr: 'inserts[0]',
                    y_data_expr: '[v / %s for v in inserts[1]]' % MiB,
                    kwargs: { s: 6 },
                  },
                  {
                    type: 'Scatter',
                    label_expr: '"after delete batches"',
                    x_data_expr: 'deletes[0]',
                    y_data_expr: '[v / %s for v in deletes[1]]' % MiB,
                    kwargs: { s: 6 },
                  },
                  {
                    type: 'Line',
                    label_expr: '"insert fit: %.2f KiB/OIR" % (fit[0] / 1024)',
                    x_data_expr: '[0, max(inserts[0])]',
                    y_data_expr: '[(fit[1] + fit[0] * x) / %s for x in [0, max(inserts[0])]]' % MiB,
                    color: 'black',
                  },
                ],
                legend: { location: 'upper left', font_size: 'x-small' },
              },
            ],
          },
        ],
      },
    },
  ],
}
