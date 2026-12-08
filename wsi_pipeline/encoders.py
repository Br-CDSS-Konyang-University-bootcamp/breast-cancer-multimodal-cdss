"""⑤ 특징 추출용 encoder 불러오기 (check_encoder.py · extract_features.py 공용)

- hoptimus0 : H-optimus-0 (Bioptimus, Apache 2.0), 병리 전용, 출력 1,536차원. 2026-11-11 확정
- resnet50  : torchvision ImageNet ResNet50, 출력 2,048차원 (비교용)
- genbio    : GenBio-PathFM (GenBio AI Community License, 비상업 · 결과물 배포 시 'Powered by GenBio AI' 표기), 출력 4,608차원.
              PathoROB 강건성 0.888 (H-optimus-0 0.812). R · G · B 채널을 따로 흑백으로 넣어 CLS를 이어 붙인다.
              transformers 필요 → 별도 환경 module2_fm. 위치 부호화가 bf16이라 GPU에서는 bf16으로 돌린다. 2026-11-27 추가
입력은 224 × 224 RGB. 첫 실행 때 가중치를 내려받는다 (H-optimus-0는 Hugging Face 로그인 필요할 수 있음)
"""
import numpy as np

DIMS = {"hoptimus0": 1536, "resnet50": 2048, "genbio": 4608}


def load_encoder(name, device):
    """(모델, 정규화 평균, 표준편차) 반환. GPU에서는 float16으로 돌린다"""
    import torch
    if name == "resnet50":
        import torchvision
        m = torchvision.models.resnet50(weights="IMAGENET1K_V2")
        m.fc = torch.nn.Identity()
        mean, std = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
    elif name == "hoptimus0":
        import timm   # 모델 카드 기준 설정
        m = timm.create_model("hf-hub:bioptimus/H-optimus-0", pretrained=True, init_values=1e-5, dynamic_img_size=False)
        mean, std = (0.707223, 0.578729, 0.703617), (0.211883, 0.230117, 0.177517)
    elif name == "genbio":
        import os
        from transformers import AutoModel   # 모델 저장소 코드 검토함 (2026-11-27: 구조 정의만, 외부 접속 · 파일 쓰기 없음)
        rev = os.environ.get("GENBIO_REVISION", "6eab2a4ea6fbaee16e5f193187952042ebe5d3ec")   # 2026-11-27 받은 커밋으로 고정 (재현용)
        m = AutoModel.from_pretrained("genbio-ai/genbio-pathfm", trust_remote_code=True, revision=rev)
        print("GenBio-PathFM 커밋:", getattr(m.config, "_commit_hash", None))
        mean, std = (0.697, 0.575, 0.728), (0.188, 0.240, 0.187)
    else:
        raise ValueError(name)
    m.eval().to(device)
    if device == "cuda":
        m.to(torch.bfloat16) if name == "genbio" else m.half()
    return m, mean, std


def embed_uint8(model, batch_uint8, mean, std, device):
    """(N, 224, 224, 3) uint8 배열 → (N, D) float32 특징"""
    import torch
    x = torch.from_numpy(np.ascontiguousarray(batch_uint8)).to(device).permute(0, 3, 1, 2).float().div_(255)
    m = torch.tensor(mean, device=device).view(1, 3, 1, 1)
    s = torch.tensor(std, device=device).view(1, 3, 1, 1)
    x = (x - m) / s
    x = x.to(next(model.parameters()).dtype).contiguous()   # 모델과 같은 정밀도, 메모리 연속 (GenBio는 내부에서 .view를 씀)
    with torch.inference_mode():
        return model(x).float().cpu().numpy()
