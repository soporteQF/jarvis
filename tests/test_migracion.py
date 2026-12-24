"""Al pasar al repositorio público, tu perfil y tu minero se recuperan de la versión anterior de tu copia."""

import shutil
import subprocess

import pytest
import yaml

from jarvis.migracion import migrar

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="sin git")


def git(carpeta, *args):
    return subprocess.run(["git", "-C", str(carpeta), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          capture_output=True, text=True, check=True).stdout.strip()


def test_recupera_perfil_y_minero_al_cambiar_al_repo_publico(tmp_path):
    raiz = tmp_path / "jarvis"
    (raiz / "config").mkdir(parents=True)
    (raiz / "src" / "jarvis").mkdir(parents=True)
    git(raiz, "init", "-q", "-b", "main")
    (raiz / ".gitignore").write_text("config/jarvis.yaml\ndatos/\n")
    (raiz / "config" / "perfil.md").write_text("- Me llamo Ana y vivo en Cusco.\n", encoding="utf-8")
    (raiz / "src" / "jarvis" / "config.py").write_text(
        'minero_repo: str = "ana/mi-minero"\nminero_archivo: str = "panel/datos.json"\n')
    git(raiz, "add", "-A")
    git(raiz, "commit", "-qm", "versión privada")
    (raiz / "config" / "jarvis.yaml").write_text("usuario:\n  nombre: Ana\ncerebro:\n  historial: 30\n", encoding="utf-8")

    # La versión pública llega con otra historia; el actualizador hace checkout -f como en tu laptop.
    git(raiz, "checkout", "-q", "--orphan", "publica")
    git(raiz, "rm", "-q", "-r", "--cached", "config/perfil.md")
    (raiz / "config" / "perfil.md").unlink()
    (raiz / "src" / "jarvis" / "config.py").write_text('minero_repo: str = ""\nminero_archivo: str = ""\n')
    git(raiz, "add", "-A")
    git(raiz, "commit", "-qm", "versión pública")
    nueva = git(raiz, "rev-parse", "HEAD")
    git(raiz, "checkout", "-q", "-f", "-B", "main", nueva)
    assert not (raiz / "config" / "perfil.md").exists()

    hechos = migrar(raiz)
    assert set(hechos) == {"perfil", "minero", "historial"}
    assert "Me llamo Ana" in (raiz / "config" / "perfil.md").read_text(encoding="utf-8")
    datos = yaml.safe_load((raiz / "config" / "jarvis.yaml").read_text(encoding="utf-8"))
    assert datos["minero_repo"] == "ana/mi-minero" and datos["minero_archivo"] == "panel/datos.json"
    assert datos["cerebro"]["historial"] == 16 and datos["usuario"]["nombre"] == "Ana"
    assert migrar(raiz) == []  # solo una vez


def test_instalacion_nueva_no_inventa_nada(tmp_path):
    raiz = tmp_path / "jarvis"
    (raiz / "config").mkdir(parents=True)
    git(raiz, "init", "-q", "-b", "main")
    (raiz / "LEEME").write_text("hola")
    git(raiz, "add", "-A")
    git(raiz, "commit", "-qm", "inicio")
    assert migrar(raiz) == []
    assert not (raiz / "config" / "perfil.md").exists()
