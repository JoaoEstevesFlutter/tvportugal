desktop_file = install_data(
  '@0@.desktop'.format(app_id),
  install_dir: join_paths(get_option('datadir'), 'applications'),
)

desktop_utils = find_program('desktop-file-validate', required: false)
if desktop_utils.found()
  test('Validate desktop file', desktop_utils,
    args: [files('@0@.desktop'.format(app_id))])
endif

install_data(
  '@0@.metainfo.xml'.format(app_id),
  install_dir: join_paths(get_option('datadir'), 'metainfo'),
)

appstreamcli = find_program('appstreamcli', required: false)
if appstreamcli.found()
  test('Validate metainfo file', appstreamcli,
    args: ['validate', '--no-net', '--explain', files('@0@.metainfo.xml'.format(app_id))])
endif

install_data(
  'icons/hicolor/scalable/apps/@0@.svg'.format(app_id),
  install_dir: join_paths(get_option('datadir'), 'icons/hicolor/scalable/apps'),
)

install_data(
  'icons/hicolor/symbolic/apps/@0@-symbolic.svg'.format(app_id),
  install_dir: join_paths(get_option('datadir'), 'icons/hicolor/symbolic/apps'),
)
