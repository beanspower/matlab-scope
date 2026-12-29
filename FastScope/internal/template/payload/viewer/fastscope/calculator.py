"""Safe, bounded waveform expressions; no Python eval, original files are read-only."""
import ast
import math
import operator
import re

import numpy as np

_FUN = {'abs','sqrt','min','max','avg','rms','integral','frequency','freq'}
_BIN = {ast.Add:np.add,ast.Sub:np.subtract,ast.Mult:np.multiply,ast.Div:np.divide,ast.Pow:np.power}

def _number(node):
    sign=1.0
    if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
        sign=-1.0 if isinstance(node.op,ast.USub) else 1.0
        node=node.operand
    if not isinstance(node,ast.Constant) or type(node.value) not in (float,int):
        raise ValueError('Expected a numeric literal.')
    try: value=sign*float(node.value)
    except (ValueError,OverflowError): raise ValueError('Numeric literal out of range.') from None
    if not math.isfinite(value): raise ValueError('Numeric literal must be finite.')
    return value

def _parse(expr,signals):
    if not isinstance(expr,str) or not 1<=len(expr)<=512: raise ValueError('Expression must be 1..512 characters.')
    try: node=ast.parse(expr.strip().replace('^','**'),mode='eval').body
    except (SyntaxError,RecursionError,ValueError) as e: raise ValueError('Invalid calculation syntax.') from e
    if sum(1 for _ in ast.walk(node))>128: raise ValueError('Expression is too complex.')
    refs=[]
    def check(n,depth=0):
        if depth>16: raise ValueError('Expression is nested too deeply.')
        if isinstance(n,ast.Name):
            if not re.fullmatch(r'S[1-9][0-9]*',n.id) or n.id not in signals:
                raise ValueError('Unknown signal: '+n.id)
            if n.id not in refs: refs.append(n.id)
        elif isinstance(n,ast.Constant):_number(n)
        elif isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.UAdd,ast.USub)):check(n.operand,depth+1)
        elif isinstance(n,ast.BinOp) and type(n.op) in _BIN:
            if isinstance(n.op,ast.Pow) and abs(_number(n.right))>16:
                raise ValueError('Exponent must be a numeric literal in [-16,16].')
            check(n.left,depth+1);check(n.right,depth+1)
        elif (isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in _FUN
              and not n.keywords and 1<=len(n.args)<=(2 if n.func.id in ('min','max') else 1)):
            for a in n.args: check(a,depth+1)
        else:raise ValueError('Only signal tokens, numbers, arithmetic, and listed functions are supported.')
    check(node)
    if len(refs)>8:raise ValueError('Use at most 8 distinct signal tokens per expression.')
    return node,refs

def calculate(run, expression, signals, start, stop, name='Calculated', *,
              alignment='linear', max_samples=None, output_dir=None, progress=None, cancel=None):
    """Calculate on original samples. Optionally impose a caller-selected row limit.
    No default sample limit. First referenced signal supplies the time grid;
    mixed-rate inputs are clipped to their common observed support. Raw input
    records are never modified. A waveform result is a new caller-owned path.
    """
    from .h22_calculation import calculate_snapshot
    _, refs = _parse(expression,signals)
    values = {k:((run,signals[k]) if isinstance(signals[k],str) else signals[k]) for k in refs}
    if max_samples is not None:
        limit = operator.index(max_samples)
        if limit <= 0:
            raise ValueError('Explicit sample limit must be positive.')
        for k,(src,ch) in values.items():
            g,_ = src._lookup[ch]
            with g.path.open('rb') as f:
                a,b = g.interval(f,float(start),float(stop))
            if b-a>limit:
                raise ValueError(f'{k} has {b-a:,} raw samples; caller-selected limit {limit:,}.')
    return calculate_snapshot(expression,values,start,stop,name,alignment,output_dir,progress,cancel)
