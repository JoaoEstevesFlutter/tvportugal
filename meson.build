project('tv-portugal',
  version: '1.0.0',
  meson_version: '>= 0.59.0',
  license: 'GPL-3.0-or-later',
)

app_id = 'io.github.joaoestevesflutter.tvportugal'
pkgdatadir = join_paths(get_option('prefix'), get_option('datadir'), meson.project_name())
localedir = join_paths(get_option('prefix'), get_option('localedir'))
licensesdir = join_paths(get_option('prefix'), get_option('datadir'), 'licenses', app_id)

i18n = import('i18n')
gnome = import('gnome')
python = import('python')
py_install = python.find_installation('python3', required: true)

conf = configuration_data()
conf.set('PYTHON', py_install.full_path())
conf.set('VERSION', meson.project_version())
conf.set('pkgdatadir', pkgdatadir)
conf.set('localedir', localedir)

configure_file(
  input: 'tv-portugal.in',
  output: 'tv-portugal',
  configuration: conf,
  install: true,
  install_dir: get_option('bindir'),
  install_mode: 'rwxr-xr-x',
)

install_subdir('tv_portugal',
  install_dir: pkgdatadir,
  exclude_directories: ['__pycache__'],
)

install_data('LICENSE',
  install_dir: licensesdir,
)

subdir('data')
subdir('po')

gnome.post_install(
  gtk_update_icon_cache: true,
  update_desktop_database: true,
)
