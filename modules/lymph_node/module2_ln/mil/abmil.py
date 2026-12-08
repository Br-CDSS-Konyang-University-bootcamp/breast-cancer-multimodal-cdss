"""gated attention MIL (Ilse et al., ICML 2018) — 슬라이드 하나 = 패치 특징 묶음(bag) 하나

패치 특징 (N × 1,536) → 작은 신경망 → 패치마다 attention 점수 → 점수로 가중 평균한 슬라이드 벡터 → 전이 확률 1개
attention 점수는 나중에 히트맵 · 주목 조각에 그대로 쓴다.
n_out > 1이면 확률 대신 구간별 점수 n_out개를 낸다 (3구간: N0 / 1–2개 / 3개 이상).
clin_dim > 0이면 임상 정보를 작은 신경망(MLP)에 통과시켜 슬라이드 벡터 옆에 붙인 뒤 확률을 낸다 (사진 + 임상 결합).
"""
import torch
from torch import nn


class GatedABMIL(nn.Module):
    def __init__(self, in_dim=1536, hid=512, att=256, dropout=0.25, clin_dim=0, clin_hid=64, n_out=1):
        super().__init__()
        self.fc = nn.Sequential(nn.Linear(in_dim, hid), nn.ReLU(), nn.Dropout(dropout))
        self.att_v = nn.Sequential(nn.Linear(hid, att), nn.Tanh())
        self.att_u = nn.Sequential(nn.Linear(hid, att), nn.Sigmoid())
        self.att_w = nn.Linear(att, 1)
        self.clin = nn.Sequential(nn.Linear(clin_dim, clin_hid), nn.ReLU(), nn.Dropout(dropout),
                                  nn.Linear(clin_hid, clin_hid), nn.ReLU()) if clin_dim else None
        self.head = nn.Sequential(nn.Dropout(dropout), nn.Linear(hid + (clin_hid if clin_dim else 0), n_out))

    def forward(self, x, c=None):
        """x: (N, in_dim), c: (clin_dim,) 또는 None → (로짓 스칼라 · n_out > 1이면 (n_out,), attention (N,), 슬라이드 벡터 (hid,))"""
        h = self.fc(x)
        a = self.att_w(self.att_v(h) * self.att_u(h)).squeeze(-1)   # (N,)
        a = torch.softmax(a, dim=0)
        z = (a.unsqueeze(-1) * h).sum(0)                              # (hid,)
        zc = torch.cat([z, self.clin(c)]) if self.clin is not None else z
        out = self.head(zc)
        return (out.squeeze(-1) if out.shape[-1] == 1 else out), a, z
