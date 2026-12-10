"""Moving a Builder/source checkout must not poison the shared online build cache."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('wonder_online', Path(__file__).resolve().parents[1] / 'nx2/wonder_online.py')
online = importlib.util.module_from_spec(spec)
spec.loader.exec_module(online)


class CacheTests(unittest.TestCase):
    def test_paths_with_shell_and_cmake_syntax_get_aliased(self):
        for name in ('(Recomps)', '[Recomps]', 'Wonder & Mario', '100%!', 'a;b', 'a^b', '$data', '遊戲', 'a' * 160):
            with self.subTest(name=name):
                self.assertTrue(online.needs_build_alias('C:/Games/' + name))
        self.assertFalse(online.needs_build_alias(r'C:\Games\Super Mario Wonder'))

    @unittest.skipUnless(os.name == 'nt', 'Windows junctions required')
    def test_builder_game_file_link_uses_literal_paths(self):
        spec = importlib.util.spec_from_file_location('make_wonder', Path(__file__).resolve().parents[1] / 'nx2/make_wonder.py')
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            dump, install = base / 'Dump & 100% (日本語)', base / "Wonder ; [trial] '!"
            dump.mkdir()
            install.mkdir()
            (dump / 'test.txt').write_text('example')
            link = install / 'romfs'
            self.assertTrue(builder.junction(link, dump))
            self.assertEqual((link / 'test.txt').read_text(), 'example')
            self.assertTrue(builder.junction(link, dump))
            os.rmdir(link)
            self.assertEqual((dump / 'test.txt').read_text(), 'example')
            link.mkdir()
            self.assertFalse(builder.junction(link, dump))

    @unittest.skipUnless(os.name == 'nt', 'Windows junctions required')
    def test_aliases_preserve_targets_and_go_away_on_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve() / '(work) [test] ; &'
            work, source, compiler = base / 'work', base / 'source', base / 'llvm/bin/clang.exe'
            for path in (work, source, compiler.parent):
                path.mkdir(parents=True)
            (source / 'source.txt').write_text('source')
            compiler.write_text('compiler')
            with self.assertRaisesRegex(RuntimeError, 'build failed'):
                with online.online_build_paths(work, source, compiler) as aliases:
                    self.assertFalse(online.needs_build_alias(*aliases))
                    self.assertEqual((aliases[1] / 'source.txt').read_text(), 'source')
                    self.assertEqual(aliases[2].read_text(), 'compiler')
                    (aliases[0] / 'build.txt').write_text('build')
                    raise RuntimeError('build failed')
            self.assertTrue(all(not path.exists() for path in aliases))
            self.assertEqual((work / 'build.txt').read_text(), 'build')
            self.assertEqual((source / 'source.txt').read_text(), 'source')
            self.assertEqual(compiler.read_text(), 'compiler')

    @unittest.skipUnless(os.name == 'nt', 'Windows drive mapping required')
    def test_special_character_temp_gets_a_plain_path(self):
        with tempfile.TemporaryDirectory() as directory:
            unusual = Path(directory).resolve() / 'Temp (試験) & 100%!;'
            unusual.mkdir()
            with online.plain_windows_directory(unusual) as alias:
                self.assertFalse(online.needs_build_alias(alias))
                (alias / 'check.txt').write_text('temporary')
            self.assertFalse(alias.exists())
            self.assertEqual((unusual / 'check.txt').read_text(), 'temporary')

    @unittest.skipUnless(os.name == 'nt' and os.environ.get('WONDER_TEST_CLANG'), 'pinned Windows compiler required')
    def test_windows_final_link_in_percent_paths(self):
        root = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(root / 'nx2'))
        try:
            import build
        finally:
            sys.path.remove(str(root / 'nx2'))
        with tempfile.TemporaryDirectory() as directory:
            unusual = Path(directory) / 'Wonder (試験) & 100% [test]'
            unusual.mkdir()
            source, output, link_map = (unusual / name for name in ('probe.c', 'probe.exe', 'probe.map'))
            source.write_text('int main(void) { return 0; }\n')
            command = [os.environ['WONDER_TEST_CLANG'], '-fuse-ld=lld', str(source),
                       '-Xlinker', '-Xlink=/map:' + str(link_map), '-o', str(output)]
            with patch.dict(os.environ, TMP=str(unusual), TEMP=str(unusual), TMPDIR=str(unusual)):
                result = build.run_link_command(command, str(output))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(output.is_file())
            self.assertGreater(link_map.stat().st_size, 0)

    @unittest.skipUnless(os.name == 'nt' and all(os.environ.get(k) for k in (
        'WONDER_TEST_CMAKE_ZIP', 'WONDER_TEST_NINJA_ZIP', 'WONDER_TEST_CLANG')), 'pinned Windows tools required')
    def test_online_runtime_builds_in_windows_paths_with_punctuation(self):
        import shutil

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            for name in ('(Recomps)', "Wonder (試験) [test] & 100%! ; $ ^ # @ + = , ' \x60", 'a' * 151):
                with self.subTest(name=name):
                    out = base / name / 'work'
                    tools_dir = out / 'online-tools'
                    tools_dir.mkdir(parents=True)
                    for spec, env in zip(online.TOOLS, ('WONDER_TEST_CMAKE_ZIP', 'WONDER_TEST_NINJA_ZIP')):
                        shutil.copyfile(os.environ[env], tools_dir / (spec[0] + '-' + spec[1][:12] + '.zip'))
                    libs = online.libraries(out, os.environ['WONDER_TEST_CLANG'], 4)
                    self.assertEqual(len([path for path in libs if path.endswith('.a')]), 9)
                    self.assertEqual(Path(libs[0]).parent, out / 'online')
                    self.assertTrue(all(Path(path).is_file() for path in libs if path.endswith('.a')))
                    # The next Builder step gets the real paths, not dangling aliases.
                    ar = Path(os.environ['WONDER_TEST_CLANG']).with_name('llvm-ar.exe')
                    result = subprocess.run([str(ar), 't', libs[0]], capture_output=True)
                    self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
                    self.assertIn(b'transport.cpp.obj', result.stdout)

    def test_dirty_manifest_retries_only_once(self):
        dirty = (1, online._DIRTY_MANIFEST + '100 tries, perhaps system time is not set')
        with patch.object(online, '_cmake_run', side_effect=[(0, ''), dirty, (0, ''), dirty]) as run:
            with self.assertRaisesRegex(online.OnlineBuildError, 'still dirty after 100 tries'):
                online._build_runtime(['cmake', '-S', 'source'], ['cmake', '--build', 'online'], [], {})
        self.assertEqual([call.args[0] for call in run.call_args_list], [
            ['cmake', '-S', 'source'], ['cmake', '--build', 'online'],
            ['cmake', '--fresh', '-DCMAKE_SUPPRESS_REGENERATION=ON', '-S', 'source'],
            ['cmake', '--build', 'online'],
        ])

    def test_other_build_errors_are_preserved_without_retry(self):
        with patch.object(online, '_cmake_run', side_effect=[(0, ''), (1, 'error: compiler failed')]) as run:
            with self.assertRaisesRegex(online.OnlineBuildError, 'error: compiler failed'):
                online._build_runtime(['cmake', '-S', 'source'], ['cmake', '--build', 'online'], [], {})
        self.assertEqual(run.call_count, 2)

    @unittest.skipUnless(os.environ.get('WONDER_TEST_CMAKE'), 'set WONDER_TEST_CMAKE for CMake literal test')
    def test_cmake_literal_preserves_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            script, output = base / 'check.cmake', base / 'result.txt'
            paths = ['C:/Games/Wonder – édition/clang.exe', 'C:/a ]=] ]] ${NAME};/clang.exe']
            script.write_text(''.join('file(APPEND ' + online.cmake_literal(output.as_posix()) + ' ' +
                                      online.cmake_literal(path + "\n") + ')\n' for path in paths), encoding='utf-8')
            result = subprocess.run([os.environ['WONDER_TEST_CMAKE'], '-P', str(script)], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', errors='replace'))
            self.assertEqual(output.read_text(encoding='utf-8').splitlines(), paths)

    def test_unknown_compiler_cache_is_refreshed(self):
        with tempfile.TemporaryDirectory() as directory:
            build = Path(directory)
            source = build / 'source'
            (build / 'CMakeCache.txt').write_text('CMAKE_HOME_DIRECTORY:INTERNAL=' + str(source) + '\n', encoding='utf-8')
            version = build / 'CMakeFiles' / '4.1.4'
            version.mkdir(parents=True)
            for lang in ('C', 'CXX'):
                (version / ('CMake' + lang + 'Compiler.cmake')).write_text(
                    'set(CMAKE_' + lang + '_COMPILER_ID "")\n', encoding='utf-8')
            self.assertEqual(online.cmake_source_args(build, source, check_compiler=True), ['--fresh'])
            for lang in ('C', 'CXX'):
                (version / ('CMake' + lang + 'Compiler.cmake')).write_text(
                    'set(CMAKE_' + lang + '_COMPILER_ID "Clang")\n', encoding='utf-8')
            self.assertEqual(online.cmake_source_args(build, source, check_compiler=True), [])

    def test_unknown_compilers_are_not_built(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(online, '_cmake_run', return_value=(0, '')) as run:
                with self.assertRaisesRegex(online.OnlineBuildError, 'could not identify'):
                    online._build_runtime(['cmake', '-S', 'source'], ['cmake', '--build', 'online'], [], {}, directory)
            self.assertEqual(run.call_count, 1)

    def test_source_location(self):
        with tempfile.TemporaryDirectory() as directory:
            build = Path(directory)
            source = build / 'Builder tools' / 'host'
            self.assertEqual(online.cmake_source_args(build, source), [])
            cache = build / 'CMakeCache.txt'
            cache.write_text('CMAKE_HOME_DIRECTORY:INTERNAL=' + str(source) + '\n', encoding='utf-8')
            self.assertEqual(online.cmake_source_args(build, source), [])
            self.assertEqual(online.cmake_source_args(build, build / 'moved source'), ['--fresh'])
            cache.write_text('# interrupted cache\n', encoding='utf-8')
            self.assertEqual(online.cmake_source_args(build, source), ['--fresh'])

    def test_a_moved_build_folder_is_configured_again(self):
        with tempfile.TemporaryDirectory() as directory:
            build, source = Path(directory) / 'moved game' / 'online', Path(directory) / 'host'
            build.mkdir(parents=True)
            lines = ['CMAKE_HOME_DIRECTORY:INTERNAL=' + str(source), 'CMAKE_CACHEFILE_DIR:INTERNAL=' + str(build)]
            (build / 'CMakeCache.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
            self.assertEqual(online.cmake_source_args(build, source), [])
            lines[1] = 'CMAKE_CACHEFILE_DIR:INTERNAL=' + str(Path(directory) / 'old game' / 'online')
            (build / 'CMakeCache.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
            self.assertEqual(online.cmake_source_args(build, source), ['--fresh'])

    @unittest.skipUnless(os.environ.get('WONDER_TEST_CMAKE'), 'set WONDER_TEST_CMAKE for the real configure test')
    def test_real_source_move(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            first, second, build = base/'old checkout', base/'new Builder', base/'build'
            cmake = os.environ['WONDER_TEST_CMAKE']
            project = 'cmake_minimum_required(VERSION 3.24)\nproject(CacheMove NONE)\nfile(WRITE "${CMAKE_BINARY_DIR}/configured.txt" "${CMAKE_CURRENT_SOURCE_DIR}")\n'
            for source in (first, second):
                source.mkdir()
                (source/'CMakeLists.txt').write_text(project, encoding='utf-8')
            def configure(source, extra=()):
                return subprocess.run([cmake, *extra, '-S', str(source), '-B', str(build)], capture_output=True)
            self.assertEqual(configure(first).returncode, 0)
            self.assertNotEqual(configure(second).returncode, 0)  # reproduces the reported update failure
            result = configure(second, online.cmake_source_args(build, second))
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
            self.assertEqual((build/'configured.txt').read_text(), second.as_posix())
            self.assertEqual(online.cmake_source_args(build, second), [])


if __name__ == '__main__':
    unittest.main()
