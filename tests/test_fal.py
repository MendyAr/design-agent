"""fal setup tests: local only, no network, nothing billed."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dtf_designer import fal_api  # noqa: E402


def test_load_env_reads_file_and_keeps_existing(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text('# comment\nFAL_KEY="abc"\nOTHER=1\n', encoding="utf-8")
    monkeypatch.delenv("FAL_KEY", raising=False)
    monkeypatch.setenv("OTHER", "keep")
    fal_api.load_env(env)
    assert os.environ["FAL_KEY"] == "abc"
    assert os.environ["OTHER"] == "keep"


def test_key_state_absent_without_key(tmp_path, monkeypatch):
    monkeypatch.setattr(fal_api, "ENV_FILE", tmp_path / "missing.env")
    for k in ("FAL_KEY", "FAL_KEY_ID", "FAL_KEY_SECRET"):
        monkeypatch.delenv(k, raising=False)
    assert fal_api.key_state() == "absent"


def test_only_fal_hosts_are_downloaded():
    assert fal_api._is_fal_url("https://v3.fal.media/files/x.png")
    assert fal_api._is_fal_url("https://fal.media/files/x.png")
    assert not fal_api._is_fal_url("http://v3.fal.media/files/x.png")
    assert not fal_api._is_fal_url("https://evil.example/fal.media.png")
    assert not fal_api._is_fal_url("https://notfal.media/x.png")


def test_find_files_walks_nested_result():
    result = {"images": [{"url": "https://fal.media/a.png"}, {"url": "https://fal.media/b.png"}],
              "image": {"url": "https://fal.media/c.png"}, "seed": 1}
    assert len(list(fal_api._find_files(result))) == 3


def test_parse_value():
    assert fal_api.parse_value("2") == 2
    assert fal_api.parse_value("true") is True
    assert fal_api.parse_value("a red heart") == "a red heart"


def test_cli_parses_fal_args():
    from dtf_designer.cli import _parse_fal_args
    ep, args, files, outdir, stem = _parse_fal_args(
        ["fal-ai/x", "--prompt", "a heart", "--num_images", "2",
         "--file", "image_url=in.png", "-o", "out", "--name", "heart"])
    assert ep == "fal-ai/x" and args == {"prompt": "a heart", "num_images": 2}
    assert files == {"image_url": "in.png"} and outdir == "out" and stem == "heart"


def test_split_list_name_for_several_reference_pictures():
    assert fal_api.split_list_name("image_urls.2") == ("image_urls", 2)
    assert fal_api.split_list_name("image_url") == ("image_url", None)
    assert fal_api.split_list_name("a.b") == ("a.b", None)


def test_load_env_skips_empty_values(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("FAL_BILLING_KEY=\nFAL_BILLING_KEY=real\n", encoding="utf-8")
    monkeypatch.delenv("FAL_BILLING_KEY", raising=False)
    fal_api.load_env(env)
    assert os.environ["FAL_BILLING_KEY"] == "real"
