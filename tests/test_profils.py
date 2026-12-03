"""Tests unitaires du moteur de profils matériels et de l'assistant `setup`."""

from __future__ import annotations

import json
from pathlib import Path

from kiro_local_rag.profils import (
    InfosMateriel,
    filtrer_modeles_generation_compatibles,
    generer_contenu_env,
    lire_mot_de_passe_existant,
    recommander_installation,
)
from kiro_local_rag.setup import charger_infos_sonde, executer_assistant_setup


def test_matrice_profils_cpu_8_16_32_go() -> None:
    r8 = recommander_installation(
        InfosMateriel(os_nom="linux", coeurs_physiques=4, coeurs_logiques=8, ram_totale_go=8.0)
    )
    assert r8.profil.identifiant == "cpu-eco"
    assert r8.mode_ollama == "ollama-cpu"
    assert r8.modele_generation == "qwen3:1.7b"
    assert r8.profil.activer_rerank is False
    assert r8.profil.max_loaded_models == 1

    r16 = recommander_installation(
        InfosMateriel(os_nom="linux", coeurs_physiques=6, coeurs_logiques=12, ram_totale_go=16.0)
    )
    assert r16.profil.identifiant == "cpu-equilibre"
    assert r16.modele_generation == "qwen3:4b"
    assert r16.profil.activer_rerank is False

    r32 = recommander_installation(
        InfosMateriel(os_nom="linux", coeurs_physiques=12, coeurs_logiques=24, ram_totale_go=32.0)
    )
    assert r32.profil.identifiant == "cpu-confort"
    assert r32.modele_generation == "qwen3:8b"
    assert r32.num_thread == 8


def test_wsl2_ram_limitee_ajuste_profil_et_avertit() -> None:
    infos = InfosMateriel(
        os_nom="windows",
        coeurs_physiques=8,
        coeurs_logiques=16,
        ram_totale_go=32.0,
        ram_docker_go=7.5,
    )
    reco = recommander_installation(infos)
    assert reco.profil.identifiant == "cpu-eco"
    assert any(".wslconfig" in msg for msg in reco.avertissements)


def test_apple_silicon_natif_vs_docker_cpu() -> None:
    mac16_natif = recommander_installation(
        InfosMateriel(
            os_nom="darwin",
            architecture="arm64",
            coeurs_physiques=8,
            coeurs_logiques=8,
            ram_totale_go=16.0,
            ollama_natif_detecte=True,
            ollama_natif_joignable_docker=True,
            modeles_natifs=["bge-m3:latest", "qwen3:8b"],
        )
    )
    assert mac16_natif.profil.identifiant == "apple-16"
    assert mac16_natif.mode_ollama == "natif"
    assert mac16_natif.ollama_base_url == "http://host.docker.internal:11434"
    assert mac16_natif.num_thread == 0
    assert mac16_natif.profil.activer_rerank is True
    assert mac16_natif.modeles_compatibles_detectes == ["qwen3:8b"]

    mac32_natif = recommander_installation(
        InfosMateriel(
            os_nom="darwin",
            architecture="arm64",
            ram_totale_go=32.0,
            ollama_natif_detecte=True,
            ollama_natif_joignable_docker=True,
        )
    )
    assert mac32_natif.profil.identifiant == "apple-32"
    assert mac32_natif.modele_generation == "qwen3.5:9b"

    mac_sans_natif = recommander_installation(
        InfosMateriel(
            os_nom="darwin",
            architecture="arm64",
            ram_totale_go=16.0,
            ollama_natif_detecte=False,
        )
    )
    assert mac_sans_natif.mode_ollama == "ollama-cpu"
    assert any("Metal" in msg for msg in mac_sans_natif.avertissements)


def test_gpu_nvidia_6g_8g_12g_16g() -> None:
    gpu6 = recommander_installation(
        InfosMateriel(
            os_nom="linux",
            ram_totale_go=16.0,
            gpu_nvidia=True,
            gpu_nom="RTX 3060 Laptop",
            gpu_vram_go=6.0,
            docker_gpu_disponible=True,
        )
    )
    assert gpu6.profil.identifiant == "gpu-8g"
    assert gpu6.mode_ollama == "ollama-gpu"
    assert gpu6.modele_generation == "qwen3:4b"
    assert gpu6.profil.activer_rerank is False
    assert gpu6.num_thread == 0

    gpu8 = recommander_installation(
        InfosMateriel(
            os_nom="windows",
            ram_totale_go=32.0,
            gpu_nvidia=True,
            gpu_vram_go=8.0,
            docker_gpu_disponible=True,
        )
    )
    assert gpu8.profil.identifiant == "gpu-8g"
    assert gpu8.modele_generation == "qwen3:8b"

    gpu12 = recommander_installation(
        InfosMateriel(
            os_nom="linux",
            ram_totale_go=32.0,
            gpu_nvidia=True,
            gpu_vram_go=12.0,
            docker_gpu_disponible=True,
        )
    )
    assert gpu12.profil.identifiant == "gpu-12g"
    assert gpu12.modele_generation == "qwen3.5:9b"
    assert gpu12.profil.activer_rerank is True

    gpu16 = recommander_installation(
        InfosMateriel(
            os_nom="linux",
            ram_totale_go=64.0,
            gpu_nvidia=True,
            gpu_vram_go=16.0,
            docker_gpu_disponible=True,
        )
    )
    assert gpu16.profil.identifiant == "gpu-12g"
    assert gpu16.modele_generation == "qwen3:14b"


def test_filtrer_modeles_compatibles_et_env_generation(tmp_path: Path) -> None:
    filtres = filtrer_modeles_generation_compatibles(
        ["bge-m3:latest", "nomic-embed-text:latest", "qwen3:4b", "gemma3:4b"]
    )
    assert filtres == ["gemma3:4b", "qwen3:4b"]

    reco = recommander_installation(
        InfosMateriel(
            os_nom="linux",
            ram_totale_go=16.0,
            ollama_natif_detecte=True,
            ollama_natif_joignable_docker=True,
        )
    )
    contenu = generer_contenu_env(reco, mot_de_passe_pg="mdp_secret_123")
    assert "COMPOSE_PROFILES=\n" in contenu
    assert "OLLAMA_BASE_URL=http://host.docker.internal:11434\n" in contenu
    assert "RAG_PG_PASSWORD=mdp_secret_123\n" in contenu

    fichier_env = tmp_path / ".env"
    fichier_env.write_text(contenu, encoding="utf-8")
    assert lire_mot_de_passe_existant(fichier_env) == "mdp_secret_123"


def test_assistant_setup_non_interactif_et_conservation_mot_de_passe(tmp_path: Path) -> None:
    sonde = tmp_path / "sonde.json"
    sonde.write_text(
        json.dumps(
            {
                "os_nom": "windows",
                "architecture": "x86_64",
                "coeurs_physiques": 8,
                "coeurs_logiques": 16,
                "ram_totale_go": 16.0,
                "ram_docker_go": 12.0,
                "gpu_nvidia": False,
                "ollama_natif_detecte": False,
            }
        ),
        encoding="utf-8",
    )
    env_cible = tmp_path / ".env"

    code1 = executer_assistant_setup(
        fichier_sonde=str(sonde),
        fichier_env=str(env_cible),
        non_interactif=True,
        fonction_test_ollama=lambda: (False, []),
    )
    assert code1 == 0
    assert env_cible.exists()
    mdp_initial = lire_mot_de_passe_existant(env_cible)
    assert mdp_initial is not None and len(mdp_initial) >= 24

    # Relance : le mot de passe PostgreSQL existant est préservé (même fichier et fichier distinct)
    code2 = executer_assistant_setup(
        fichier_sonde=str(sonde),
        fichier_env=str(env_cible),
        non_interactif=True,
        fonction_test_ollama=lambda: (False, []),
    )
    assert code2 == 0
    assert lire_mot_de_passe_existant(env_cible) == mdp_initial

    env_sortie = tmp_path / ".env.sortie"
    code3 = executer_assistant_setup(
        fichier_sonde=str(sonde),
        fichier_env=str(env_sortie),
        fichier_env_existant=str(env_cible),
        non_interactif=True,
        fonction_test_ollama=lambda: (False, []),
    )
    assert code3 == 0
    assert lire_mot_de_passe_existant(env_sortie) == mdp_initial


def test_assistant_setup_ollama_natif_bloque_choix_aide(tmp_path: Path) -> None:
    sonde = tmp_path / "sonde.json"
    sonde.write_text(
        json.dumps(
            {
                "os_nom": "windows",
                "ram_totale_go": 16.0,
                "ollama_natif_detecte": True,
            }
        ),
        encoding="utf-8",
    )
    env_cible = tmp_path / ".env"
    infos = charger_infos_sonde(str(sonde))
    assert infos.ollama_natif_detecte is True

    code = executer_assistant_setup(
        fichier_sonde=str(sonde),
        fichier_env=str(env_cible),
        non_interactif=False,
        fonction_input=lambda _prompt: "2",
        fonction_test_ollama=lambda: (False, []),
    )
    assert code == 2
    assert not env_cible.exists()


def test_assistant_setup_choix_profil_modele_natif_et_interruption(tmp_path: Path) -> None:
    sonde = tmp_path / "sonde.json"
    sonde.write_text(
        json.dumps({"os_nom": "linux", "ram_totale_go": 16.0}),
        encoding="utf-8",
    )
    env_cible = tmp_path / ".env"
    reponses = iter(["p", "1", "1"])

    code = executer_assistant_setup(
        fichier_sonde=str(sonde),
        fichier_env=str(env_cible),
        non_interactif=False,
        fonction_input=lambda _prompt: next(reponses),
        fonction_test_ollama=lambda: (True, ["bge-m3:latest", "gemma3:4b"]),
    )
    assert code == 0
    contenu = env_cible.read_text(encoding="utf-8")
    assert "RAG_PROFIL=cpu-eco\n" in contenu
    assert "RAG_MODEL_GEN=gemma3:4b\n" in contenu
    assert "COMPOSE_PROFILES=\n" in contenu

    # Vérifie que KeyboardInterrupt / EOFError retourne proprement le code 2
    def interrompre(_prompt: str) -> str:
        raise KeyboardInterrupt

    env_annule = tmp_path / ".env.annule"
    code_int = executer_assistant_setup(
        fichier_sonde=str(sonde),
        fichier_env=str(env_annule),
        non_interactif=False,
        fonction_input=interrompre,
        fonction_test_ollama=lambda: (False, []),
    )
    assert code_int == 2
    assert not env_annule.exists()
