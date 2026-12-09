def parse_quizzes(text):
    # نستخدم re.finditer للبحث عن أي نمط *رقم. في أي مكان في النص
    # هذا يضمن أننا لن نفوت أي سؤال حتى لو كان هناك كلام مكتوب بين الأسئلة
    matches = list(re.finditer(r'(?m)^\s*\*\d+\.(.*?)(?=\*\d+\.|\Z)', text, re.DOTALL))
    quizzes = []
    letters = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J']
    
    for i, match in enumerate(matches, 1):
        block = match.group(1)
        lines = [l.strip() for l in block.split('\n') if l.strip()]
        if len(lines) < 2: continue
        
        q = f"{i}. {lines[0]}"[:300]
        opts, c_idx, exp = [], 0, ""
        for line in lines:
            if line.lower().startswith(('#', 'شرح', 'تفسير', 'من ')): exp = line.strip()[:200]
            elif line.startswith('+'):
                opt = line[1:].strip()
                is_correct = False
                if opt.endswith(('=', '(صح)', '[صح]')):
                    is_correct = True
                    opt = re.sub(r'(=|\(صح\)|\[صح\])$', '', opt).strip()
                if is_correct: c_idx = len(opts)
                opts.append(f"{letters[len(opts)]}. {opt}"[:100])
        
        if q and len(opts) >= 2: quizzes.append({'q': q, 'opts': opts[:10], 'c': c_idx, 'e': exp})
    return quizzes
