import os
from pathlib import Path

MODEL_ID = 'minishlab/potion-base-8M'
MODEL_REVISION = 'bf8b056651a2c21b8d2565580b8569da283cab23'


def load_encoder():
    # Public weights only; never send an implicitly cached user token.
    os.environ['HF_HUB_DISABLE_IMPLICIT_TOKEN'] = '1'
    os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
    cache = os.environ.get('TRACEFIND_MODEL_CACHE', str(Path(__file__).resolve().parents[1] / '.model-cache'))
    os.environ['HF_XET_CACHE'] = str(Path(cache) / 'xet')
    from huggingface_hub import snapshot_download
    from model2vec import StaticModel
    snapshot = snapshot_download(MODEL_ID, revision=MODEL_REVISION, token=False, cache_dir=cache,
                                 allow_patterns=['config.json', 'model.safetensors', 'tokenizer.json', 'tokenizer_config.json', 'special_tokens_map.json'])
    return StaticModel.from_pretrained(snapshot, normalize=True, max_length=512, force_download=False)
