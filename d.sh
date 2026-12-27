#!/usr/bin/env bash

set -e

SRC="examples/sqrt.funny"
OUT="build/demo/sqrt"

mkdir -p "$OUT"

pause() {
    echo
    read -rp "Нажмите Enter для продолжения..."
    echo
}

stage() {
    echo
    echo "======================================"
    echo "  $1"
    echo "======================================"
    echo
}

stage "1. TOKENS — лексический анализ"
echo "python3 -m funny_compiler check $SRC --emit-tokens $OUT/tokens.txt"
python3 -m funny_compiler check "$SRC" --emit-tokens "$OUT/tokens.txt"
echo "Создан файл: $OUT/tokens.txt"
pause

stage "2. AST — синтаксическое дерево"
echo "python3 -m funny_compiler check $SRC --emit-ast $OUT/ast.json"
python3 -m funny_compiler check "$SRC" --emit-ast "$OUT/ast.json"
echo "Создан файл: $OUT/ast.json"
pause

stage "3. TAC — промежуточный код"
echo "python3 -m funny_compiler check $SRC --emit-ir $OUT/program.tac"
python3 -m funny_compiler check "$SRC" --emit-ir "$OUT/program.tac"
echo "Создан файл: $OUT/program.tac"
pause

stage "4. CFG — граф потока управления"
echo "python3 -m funny_compiler check $SRC --emit-cfg $OUT/cfg.dot"
python3 -m funny_compiler check "$SRC" --emit-cfg "$OUT/cfg.dot"
echo "Создан файл: $OUT/cfg.dot"
pause

stage "5. OPT — оптимизация"
echo "Без оптимизации:"
python3 -m funny_compiler check "$SRC" --no-opt --emit-ir "$OUT/before_opt.tac"
echo "С оптимизацией:"
python3 -m funny_compiler check "$SRC" --emit-ir "$OUT/after_opt.tac"
if diff -q "$OUT/before_opt.tac" "$OUT/after_opt.tac" >/dev/null; then
    echo "IR не изменился."
else
    echo "IR изменился после оптимизации."
fi
pause

stage "6. COMPILE — генерация JVM class-файла"
echo "python3 -m funny_compiler compile $SRC --out $OUT/compiled"
python3 -m funny_compiler compile "$SRC" --out "$OUT/compiled"
echo "Созданные файлы:"
find "$OUT/compiled" -type f
pause

stage "7. RUN — выполнение программы"
echo "python3 -m funny_compiler run $SRC --out $OUT/run --function main --args 10"
python3 -m funny_compiler run "$SRC" --out "$OUT/run" --function main --args 10
pause

stage "ДЕМОНСТРАЦИЯ ЗАВЕРШЕНА"
echo "Результаты находятся в $OUT"
