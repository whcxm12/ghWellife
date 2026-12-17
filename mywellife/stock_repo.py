"""Reverse repo public operations and cash effects, separate from stock cycles."""
from decimal import Decimal
import re


class StockRepoMixin:
    def add_repo(self, *, code, term_days, principal, fee, occurred_at, reason,
                 confirmation_id, actor, platform='web', broker_id='', note='',
                 same_time_order_confirmed=False):
        return self._append(dict(kind='repo', code=code, term_days=term_days,
            principal=principal, fee=fee, occurred_at=occurred_at, reason=reason,
            confirmation_id=confirmation_id, broker_id=broker_id, note=note,
            same_time_order_confirmed=same_time_order_confirmed), actor, platform)

    def settle_repo(self, *, repo_id, amount, interest, occurred_at, confirmation_id,
                    actor, platform='web', note='', same_time_order_confirmed=False):
        return self._append(dict(kind='repo_return', repo_id=repo_id, amount=amount,
            interest=interest, occurred_at=occurred_at, confirmation_id=confirmation_id,
            note=note, same_time_order_confirmed=same_time_order_confirmed), actor, platform)

    def _validate_repo(self, record):
        from .stock import money
        token = record.get('confirmation_id')
        if not isinstance(token, str) or not token.strip() or len(token) > 200:
            raise ValueError('逆回购须提供有效确认标识。')
        if record['kind'] == 'repo':
            if not isinstance(record['code'], str) or not re.fullmatch(r'\d{6}', record['code']):
                raise ValueError('请填写六位逆回购品种代码。')
            if type(record['term_days']) is not int or not 1 <= record['term_days'] <= 366:
                raise ValueError('逆回购期限须为1至366天的整数。')
            if not isinstance(record['reason'], str) or not record['reason'].strip():
                raise ValueError('请填写交易理由。')
            record['principal'] = self._decimal(record['principal'], '逆回购本金', 2)
            record['fee'] = self._decimal(record['fee'], '实际扣费', 2, zero=True)
        else:
            if type(record['repo_id']) is not int or record['repo_id'] <= 0:
                raise ValueError('请选择原逆回购成交。')
            record['amount'] = self._decimal(record['amount'], '实际回款', 2)
            record['interest'] = self._decimal(record['interest'], '到账利息', 2, zero=True)
        for key in ('principal', 'fee', 'amount', 'interest'):
            if key in record:
                record[key] = money(Decimal(record[key]))

    @staticmethod
    def _repo_duplicate(records, record):
        # Compare normalized inputs, excluding server derivations and order acknowledgement.
        fields = ('kind', 'code', 'term_days', 'principal', 'fee', 'occurred_at',
                  'reason', 'broker_id', 'note', 'repo_id', 'amount', 'interest')
        for original in records:
            if record.get('confirmation_id') == original.get('confirmation_id') and record.get('confirmation_id'):
                same = all(record.get(k) == original.get(k) for k in fields)
                label = '重复确认' if same else '确认标识内容冲突'
                raise ValueError(f'{label}，原记录 #{original["id"]}，未重复入账。')
            if record['kind'] == 'repo' and original['kind'] == 'repo' and record.get('broker_id') and record['broker_id'] == original.get('broker_id'):
                raise ValueError(f'券商流水已入账，原记录 #{original["id"]}。')
            if record['kind'] == 'repo_return' and original['kind'] == 'repo_return' and record['repo_id'] == original['repo_id']:
                raise ValueError(f'原成交 #{record["repo_id"]} 已回款，原回款记录 #{original["id"]}。')

    @staticmethod
    def _replay_repo(record, repos):
        from .stock import money
        if record['kind'] == 'repo':
            principal, fee = Decimal(record['principal']), Decimal(record['fee'])
            repos[record['id']] = dict(record, return_id=None, occupied=money(principal))
            record.update(principal_cash_delta=money(-principal), fee_cash_delta=money(-fee),
                          cash_delta=money(-principal-fee))
            return -principal-fee, principal, -fee
        original = repos.get(record['repo_id'])
        if not original:
            raise ValueError('回款日期不得早于原逆回购成交，请核对原记录。')
        if original['return_id'] is not None:
            raise ValueError(f'原成交 #{original["id"]} 已回款，原回款记录 #{original["return_id"]}。')
        principal, interest = Decimal(original['principal']), Decimal(record['interest'])
        amount = Decimal(record['amount'])
        if amount != principal + interest:
            raise ValueError(f'实际回款须等于原成交 #{original["id"]} 本金加到账利息，请核对券商流水。')
        original.update(return_id=record['id'], available_date=record['occurred_at'][:10],
                        amount=record['amount'], interest=record['interest'], occupied='0.00',
                        net_income=money(interest-Decimal(original['fee'])))
        record['cash_delta'] = money(amount)
        return amount, -principal, interest
