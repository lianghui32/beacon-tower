"""
monitor/requestmeta.py — 请求元信息统一解析（可信代理 / 客户端 IP）

APM 采集、审计日志、接口限速、登录防爆破必须使用同一套客户端 IP 口径，
否则反向代理部署下会出现互相矛盾的行为：
- 审计记的是代理地址，无法追责到真实客户端；
- 限速按 REMOTE_ADDR 计数，所有用户共享同一个代理 IP 的配额；
- APM 地域统计、攻击面统计失真。

规则（fail-closed）：
- 默认只信 REMOTE_ADDR；客户端可任意伪造 X-Forwarded-For，直接信任会污染统计与限速；
- 仅在 OBS_TRUST_XFORWARDED_FOR=1（确认部署在可信反代之后）时解析 XFF；
- 若有多层代理，用 OBS_TRUSTED_PROXY_HOPS 指定可信代理跳数（默认 1），
  从右往左取第 N 跳——最右侧由最近一层可信代理写入，比最左侧（客户端可预填）更难伪造；
- XFF 缺失/为空时回退 REMOTE_ADDR。
"""
import os

from django.conf import settings


def trust_xff():
    """是否信任 X-Forwarded-For（优先读 settings，便于测试 override_settings）"""
    obs = getattr(settings, 'OBSERVABILITY', None)
    if isinstance(obs, dict) and 'TRUST_XFORWARDED_FOR' in obs:
        return bool(obs['TRUST_XFORWARDED_FOR'])
    return os.environ.get('OBS_TRUST_XFORWARDED_FOR') == '1'


def trusted_proxy_hops():
    """可信代理跳数（1-10），非法配置回落 1"""
    obs = getattr(settings, 'OBSERVABILITY', None) or {}
    raw = obs.get('TRUSTED_PROXY_HOPS')
    if raw is None:
        raw = os.environ.get('OBS_TRUSTED_PROXY_HOPS', '1')
    try:
        hops = int(raw)
    except (TypeError, ValueError):
        hops = 1
    return max(1, min(10, hops))


def client_ip(request, max_len=60):
    """统一取客户端 IP（用于审计、限速、登录锁定、APM 采集与地域解析）"""
    if request is None:
        return ''
    if trust_xff():
        raw = request.META.get('HTTP_X_FORWARDED_FOR') or ''
        parts = [p.strip() for p in raw.split(',') if p.strip()]
        if parts:
            hops = trusted_proxy_hops()
            pick = parts[-hops] if hops <= len(parts) else parts[0]
            return pick.strip()[:max_len]
    return (request.META.get('REMOTE_ADDR') or '')[:max_len]
