
#!/usr/bin/env bash

set +e

ROOT="$(pwd)"
BUILD="$ROOT/build/demo"

mkdir -p "$BUILD"

pause() {
    echo
    read -r -p "Нажмите Enter для продолжения..."
    echo
}

section() {
    clear
    echo "========== Вопрос $1 =========="
    echo "$2"
    echo
}

# 1

section 1 "Лексер: превращение исходного текста в токены"

echo "Файл: funny_compiler/lexer.py"
grep -nE 'class Token|class Lexer|def tokenize|IDENT|INT|EOF' funny_compiler/lexer.py

echo
echo "Пример токенизации:"
python3 -m funny_compiler check examples/arithmetic.funny \
    --emit-tokens "$BUILD/tokens.txt"

cat "$BUILD/tokens.txt"

pause

# 5

section 5 "Леворекурсивная грамматика и рекурсивный спуск"

echo "Файл: funny_compiler/parser.py"
grep -nE 'def parse_|while self|match|expect' funny_compiler/parser.py | head -80

echo
echo "Пример выражения:"
grep -nE 'result.*[+*-/]' examples/arithmetic.funny | head -10

pause

# 9

section 9 "Узлы AST для присваивания"

echo "Файл: funny_compiler/ast_nodes.py"
grep -n -A12 -B3 -E 'class Assign|class ArrayAssign|class TupleAssign' funny_compiler/ast_nodes.py

echo
echo "Создание узлов в парсере:"
grep -nE 'Assign\\(|ArrayAssign\\(|TupleAssign\\(' funny_compiler/parser.py

pause

# 11

section 11 "Вывод типов"

echo "Файл: funny_compiler/semantic.py"
grep -nE 'def analyze_statement|def check_expression|def check_call_arguments|inferred|type' funny_compiler/semantic.py | head -70

echo
echo "Пример типизированных параметров и локальных переменных:"
sed -n '1,45p' examples/arithmetic.funny

pause

# 15

section 15 "Неизменяемость параметров"

echo "Проверка изменения параметра:"
cat > "$BUILD/parameter_error.funny" <<'EOF'
bad(a: int) returns result: int {
    a = 100;
    result = a;
}
EOF

cat "$BUILD/parameter_error.funny"

echo
python3 -m funny_compiler check "$BUILD/parameter_error.funny" 2>&1

echo
echo "Проверка изменения элемента массива-параметра:"
cat > "$BUILD/array_parameter_error.funny" <<'EOF'
bad(a: int[]) returns result: int[] {
    a[0] = 100;
    result = a;
}
EOF

cat "$BUILD/array_parameter_error.funny"

echo
python3 -m funny_compiler check "$BUILD/array_parameter_error.funny" 2>&1

pause

# 18

section 18 "Трёхадресный код — TAC"

echo "Файл: funny_compiler/ir.py"
grep -nE 'class .*Instruction|def .*lower|new_temp|CALL_MULTI|TUPLE_GET|MOVE' funny_compiler/ir.py | head -80

echo
echo "Создание TAC:"
python3 -m funny_compiler check examples/arithmetic.funny \
    --emit-ir "$BUILD/program.tac"

cat "$BUILD/program.tac"

pause

# 21

section 21 "Свёртка констант"

cat > "$BUILD/constant_folding.funny" <<'EOF'
calculate(n: int) returns result: int uses x: int {
    x = 2 * 3 + n;
    result = x;
}
EOF

echo "Исходный код:"
cat "$BUILD/constant_folding.funny"

echo
echo "Промежуточный код:"
python3 -m funny_compiler check "$BUILD/constant_folding.funny" \
    --emit-ir "$BUILD/constant_folding.tac"

cat "$BUILD/constant_folding.tac"

pause

# 28

section 28 "Генерация JVM-байткода"

echo "Компиляция и запуск factorial(6):"
python3 -m funny_compiler run examples/arithmetic.funny \
    --out "$BUILD/classes" \
    --function factorial \
    --args 6

echo
echo "Сгенерированные class-файлы:"
find "$BUILD/classes" -type f -name "*.class"

echo
echo "Инструкции JVM:"
CLASS_FILE="$(find "$BUILD/classes" -type f -name 'Arithmetic.class' | head -1)"

if [ -n "$CLASS_FILE" ]; then
    javap -c -p "$CLASS_FILE"
else
    find "$BUILD/classes" -type f -name "*.class" -exec javap -c -p {} \;
fi

pause

# 32

section 32 "Обнаружение неизвестной переменной"

cat > "$BUILD/unknown_variable.funny" <<'EOF'
bad() returns result: int {
    result = missing;
}
EOF

echo "Исходный код:"
cat "$BUILD/unknown_variable.funny"

echo
echo "Результат проверки:"
python3 -m funny_compiler check "$BUILD/unknown_variable.funny" 2>&1

pause

# 35

section 35 "Множественное возвращение и распаковка"

cat > "$BUILD/pair.funny" <<'EOF'
pair(x: int) returns first: int, second: int {
    first = x + 1;
    second = x + 2;
}

sumPair(x: int) returns result: int uses a: int, b: int {
    a, b = pair(x);
    result = a + b;
}
EOF

echo "Исходный код:"
cat "$BUILD/pair.funny"

echo
echo "Вызов pair(8):"
python3 -m funny_compiler run "$BUILD/pair.funny" \
    --out "$BUILD/classes" \
    --function pair \
    --args 8

echo
echo "Вызов sumPair(8):"
python3 -m funny_compiler run "$BUILD/pair.funny" \
    --out "$BUILD/classes" \
    --function sumPair \
    --args 8

pause

# 38

section 38 "Runtime и classpath"

echo "Файл: funny_compiler/java_backend.py"
grep -nE 'classpath|class_path|funny-runtime|os.pathsep|subprocess.run|java' funny_compiler/java_backend.py

echo
echo "Runtime-файлы:"
find runtime -maxdepth 2 -type f

echo
echo "Сгенерированные JAR:"
find build "$BUILD" -type f -name "*.jar" 2>/dev/null

echo
echo "Сгенерированные class-файлы:"
find "$BUILD/classes" -type f -name "*.class" 2>/dev/null

pause

# 43

section 43 "Ошибки времени выполнения"

cat > "$BUILD/runtime_errors.funny" <<'EOF'
divideByZero() returns result: int {
    result = 10 / 0;
}

readOutOfBounds(a: int[]) returns result: int {
    result = a[5];
}

negativeUpdate() returns result: int uses values: int[] {
    values[0] = 1;
    values[1] = 2;
    values[-1] = 100;
    result = values[0];
}
EOF

echo "Исходный код:"
cat "$BUILD/runtime_errors.funny"

echo
echo "1. Деление на ноль:"
python3 -m funny_compiler run "$BUILD/runtime_errors.funny" \
    --out "$BUILD/classes" \
    --function divideByZero 2>&1 || true

echo
echo "2. Чтение за границами массива:"
python3 -m funny_compiler run "$BUILD/runtime_errors.funny" \
    --out "$BUILD/classes" \
    --function readOutOfBounds \
    --args a:1,2 2>&1 || true

echo
echo "3. Обновление по отрицательному индексу:"
python3 -m funny_compiler run "$BUILD/runtime_errors.funny" \
    --out "$BUILD/classes" \
    --function negativeUpdate 2>&1 || true

pause

# 46

section 46 "Стратегия проверок компилятора"

echo "Лексический и синтаксический анализ:"
grep -nE 'def tokenize|def parse|FunnyError' funny_compiler/lexer.py funny_compiler/parser.py | head -50

echo
echo "Семантический анализ:"
grep -nE 'def analyze|unknown|неизвестн|parameter|параметр|type' funny_compiler/semantic.py | head -60

echo
echo "Генерация JVM-класса:"
grep -nE 'class .*Backend|def generate|def compile|Code|method_descriptor' funny_compiler/classfile_backend.py | head -60

echo
echo "Запуск JVM:"
grep -nE 'subprocess.run|java|classpath|RuntimeError' funny_compiler/java_backend.py | head -60

echo
echo "Поддержка assert, assume и контрактов:"
grep -nE 'ASSERT|ASSUME|assert|assume|requires|ensures|invariant|Formula' funny_compiler/*.py | head -80

pause

clear
echo "Демонстрация завершена."
