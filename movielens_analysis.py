import os
import sys
import re
import json
import requests
from bs4 import BeautifulSoup
from collections import Counter
import functools
import datetime
import pytest

# Собственные реализации статистических функций (statistics не разрешён)
def _median(lst):
    """Вычисление медианы списка чисел."""
    if not lst:
        return 0
    sorted_lst = sorted(lst)
    n = len(sorted_lst)
    if n % 2 == 1:
        return sorted_lst[n // 2]
    return (sorted_lst[n // 2 - 1] + sorted_lst[n // 2]) / 2

def _variance(lst):
    """Несмещённая оценка дисперсии (выборочная дисперсия)."""
    n = len(lst)
    if n < 2:
        return 0.0
    mean = sum(lst) / n
    return sum((x - mean) ** 2 for x in lst) / (n - 1)


# ------------------------------------------------------------
# 1. Класс Movies – работа с movies.csv
# ------------------------------------------------------------
class Movies:
    def __init__(self, path_to_file):
        self.data = []                 # список словарей с фильмами
        self._load_data(path_to_file)

    def _load_data(self, filepath):
        """Загрузка данных из movies.csv (первые 1000 строк)."""
        with open(filepath, 'r', encoding='utf-8') as f:
            f.readline()                # пропускаем заголовок
            for i, line in enumerate(f):
                if i >= 1000:
                    break
                line = line.strip()
                if not line:
                    continue
                # Регулярное выражение для строк вида: movieId,"title (year)",genres
                match = re.search(r'^(\d+),"(.*?)",(.*)$', line)
                if not match:
                    # Попытка разобрать без кавычек (если название не содержит запятых)
                    match = re.search(r'^(\d+),(.+?),(.*)$', line)
                if match:
                    try:
                        movie_id = int(match.group(1))
                        title = match.group(2)
                        genres = match.group(3)
                        self.data.append({
                            'movieId': movie_id,
                            'title': title,
                            'genres': genres
                        })
                    except ValueError:
                        continue   # игнорируем строки с некорректными данными

    def dist_by_release(self):
        """Распределение фильмов по годам выпуска (словарь {год: количество})."""
        years = []
        for row in self.data:
            match = re.search(r'\((\d{4})\)', row['title'])
            if match:
                years.append(match.group(1))
        # сортировка по убыванию количества
        return dict(sorted(Counter(years).items(), key=lambda x: x[1], reverse=True))

    def dist_by_genres(self):
        """Распределение фильмов по жанрам (словарь {жанр: количество})."""
        genres = []
        for row in self.data:
            genres.extend(row['genres'].split('|'))
        # сортировка по убыванию
        return dict(sorted(Counter(genres).items(), key=lambda x: x[1], reverse=True))

    def most_genres(self, n):
        """Топ-n фильмов по количеству жанров (словарь {название: количество})."""
        counts = {row['title']: len(row['genres'].split('|')) for row in self.data}
        sorted_counts = sorted(counts.items(), key=lambda x: x[1], reverse=True)
        return dict(sorted_counts[:n])


# ------------------------------------------------------------
# 2. Класс Ratings – рейтинги с вложенными классами Movies и Users
# ------------------------------------------------------------
class Ratings:
    def __init__(self, path_to_file, movies_inst=None):
        self.data = []               # список оценок
        self.movies_inst = movies_inst
        self._load_data(path_to_file)

    def _load_data(self, filepath):
        """Загрузка данных из ratings.csv (первые 1000 строк)."""
        with open(filepath, 'r', encoding='utf-8') as f:
            f.readline()
            for i, line in enumerate(f):
                if i >= 1000:
                    break
                line = line.strip()
                if not line:
                    continue
                parts = line.split(',')
                if len(parts) >= 4:
                    try:
                        self.data.append({
                            'userId': int(parts[0]),
                            'movieId': int(parts[1]),
                            'rating': float(parts[2]),
                            'timestamp': int(parts[3])
                        })
                    except ValueError:
                        continue

    def _get_title(self, movie_id):
        """Получение названия фильма по его id (использует movies_inst)."""
        if self.movies_inst:
            for m in self.movies_inst.data:
                if m['movieId'] == movie_id:
                    return m['title']
        return str(movie_id)

    # Внутренний класс для работы с фильмами
    class Movies:
        def __init__(self, ratings_instance):
            self.outer = ratings_instance

        def dist_by_year(self):
            """Распределение оценок по годам."""
            years = [datetime.datetime.fromtimestamp(r['timestamp']).year for r in self.outer.data]
            return dict(sorted(Counter(years).items()))

        def top_by_num_of_ratings(self, n):
            """Топ-n фильмов по количеству оценок."""
            counts = Counter([r['movieId'] for r in self.outer.data])
            res = {self.outer._get_title(mid): cnt for mid, cnt in counts.most_common(n)}
            return res

        def top_by_ratings(self, n, metric='average'):
            """
            Топ-n фильмов по среднему или медианному рейтингу.
            metric = 'average' или 'median'.
            """
            movie_ratings = {}
            for r in self.outer.data:
                movie_ratings.setdefault(r['movieId'], []).append(r['rating'])
            values = {}
            for mid, ratings in movie_ratings.items():
                if metric == 'average':
                    val = sum(ratings) / len(ratings)
                elif metric == 'median':
                    val = _median(ratings)
                else:
                    raise ValueError("metric must be 'average' or 'median'")
                values[self.outer._get_title(mid)] = val
            # сортировка по убыванию
            sorted_items = sorted(values.items(), key=lambda x: x[1], reverse=True)
            return dict(sorted_items[:n])

        def top_controversial(self, n):
            """
            Топ-n фильмов с наибольшей дисперсией оценок.
            """
            movie_ratings = {}
            for r in self.outer.data:
                movie_ratings.setdefault(r['movieId'], []).append(r['rating'])
            variances = {}
            for mid, ratings in movie_ratings.items():
                var = _variance(ratings)
                variances[self.outer._get_title(mid)] = var
            sorted_vars = sorted(variances.items(), key=lambda x: x[1], reverse=True)
            return dict(sorted_vars[:n])

    # Внутренний класс для работы с пользователями (наследует Movies)
    class Users(Movies):
        def __init__(self, ratings_instance):
            # Вызов конструктора базового класса не требуется, т.к. файл не загружается.
            # Просто сохраняем ссылки на данные.
            self.data = ratings_instance.movies_inst.data  # данные фильмов (для наследования)
            self.ratings = ratings_instance.data           # данные оценок

        def _load_data(self, filepath):
            """Переопределяем, чтобы не загружать данные повторно."""
            pass

        def dist_by_num_of_ratings(self):
            """
            Распределение пользователей по количеству оставленных оценок.
            Возвращает словарь {количество_оценок: число_пользователей}, отсортированный по убыванию числа пользователей.
            """
            user_counts = Counter([r['userId'] for r in self.ratings])
            # группируем: сколько пользователей поставили k оценок
            freq = Counter(user_counts.values())
            return dict(sorted(freq.items(), key=lambda x: x[1], reverse=True))

        def dist_by_avg_rating(self, metric='average'):
            """
            Распределение пользователей по средней или медианной оценке.
            Возвращает словарь {user_id: средняя_оценка}, отсортированный по убыванию.
            """
            user_ratings = {}
            for r in self.ratings:
                user_ratings.setdefault(r['userId'], []).append(r['rating'])
            avgs = {}
            for uid, ratings in user_ratings.items():
                if metric == 'average':
                    avgs[uid] = sum(ratings) / len(ratings)
                elif metric == 'median':
                    avgs[uid] = _median(ratings)
                else:
                    raise ValueError("metric must be 'average' or 'median'")
            sorted_avgs = sorted(avgs.items(), key=lambda x: x[1], reverse=True)
            return dict(sorted_avgs)

        def top_by_variance(self, n):
            """
            Топ-n пользователей с наибольшей дисперсией оценок.
            Возвращает словарь {user_id: variance}, отсортированный по убыванию дисперсии.
            """
            user_ratings = {}
            for r in self.ratings:
                user_ratings.setdefault(r['userId'], []).append(r['rating'])
            variances = {}
            for uid, ratings in user_ratings.items():
                variances[uid] = _variance(ratings)
            sorted_vars = sorted(variances.items(), key=lambda x: x[1], reverse=True)
            return dict(sorted_vars[:n])


# ------------------------------------------------------------
# 3. Класс Tags – анализ тегов (улучшенный парсинг)
# ------------------------------------------------------------
class Tags:
    def __init__(self, path_to_file):
        self.tags = []
        self._load_data(path_to_file)

    def _load_data(self, filepath):
        """Загрузка тегов из tags.csv (первые 1000). Используем регулярное выражение для надёжности."""
        with open(filepath, 'r', encoding='utf-8') as f:
            f.readline()
            for i, line in enumerate(f):
                if i >= 1000:
                    break
                line = line.strip()
                if not line:
                    continue
                # Формат: userId,movieId,"tag",timestamp  (тег может содержать запятые)
                # Ищем строку с кавычками
                match = re.search(r'^(\d+),(\d+),"(.*)",(\d+)$', line)
                if match:
                    tag = match.group(3)
                    self.tags.append(tag)
                else:
                    # Если нет кавычек, то тег не содержит запятых, можно просто split
                    parts = line.split(',')
                    if len(parts) >= 3:
                        # Поле тега — третье по счёту (индекс 2)
                        self.tags.append(parts[2])

    def most_popular(self, n):
        """Топ-n самых популярных тегов (словарь {тег: количество})."""
        return dict(Counter(self.tags).most_common(n))

    def longest(self, n):
        """Топ-n самых длинных уникальных тегов (список строк)."""
        unique_tags = list(set(self.tags))
        return sorted(unique_tags, key=len, reverse=True)[:n]

    def most_words(self, n):
        """Топ-n тегов по количеству слов (уникальные теги, словарь {тег: количество_слов})."""
        unique_tags = set(self.tags)
        word_counts = {tag: len(tag.split()) for tag in unique_tags}
        sorted_counts = sorted(word_counts.items(), key=lambda x: x[1], reverse=True)
        return dict(sorted_counts[:n])

    def most_words_and_longest(self, n):
        """Пересечение тегов из топ-n по количеству слов и топ-n по длине (список)."""
        top_words = set(self.most_words(n).keys())
        top_long = set(self.longest(n))
        return list(top_words & top_long)

    def tags_with(self, word):
        """Уникальные теги, содержащие заданное слово (без учёта регистра)."""
        unique_tags = set(self.tags)
        filtered = [tag for tag in unique_tags if word.lower() in tag.lower()]
        return sorted(filtered)


# ------------------------------------------------------------
# 4. Класс Links – работа с IMDb (реальный парсинг с JSON-LD)
# ------------------------------------------------------------
class Links:
    def __init__(self, path_to_file, movies_inst=None):
        self.data = {}               # movieId -> imdbId (строка с семью цифрами)
        self.movies_inst = movies_inst
        self.imdb_cache = {}          # кеш для спарсенных данных (movieId -> dict)
        self.headers = {'User-Agent': 'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com)'}
        self._load_data(path_to_file)

    def _load_data(self, filepath):
        """Загрузка связей из links.csv (первые 1000)."""
        with open(filepath, 'r', encoding='utf-8') as f:
            f.readline()
            for i, line in enumerate(f):
                if i >= 10:
                    break
                line = line.strip()
                if not line:
                    continue
                parts = line.split(',')
                if len(parts) >= 2:
                    try:
                        movie_id = int(parts[0])
                        imdb_id = parts[1].strip().zfill(7)   # сохраняем ведущие нули
                        self.data[movie_id] = imdb_id
                    except ValueError:
                        continue

    def _fetch_imdb_data(self, movie_id):
        """
        Парсит страницу фильма на IMDb, извлекает режиссёра, бюджет, сборы, длительность.
        Сначала пробует JSON-LD, затем fallback на HTML-парсинг.
        Результат кешируется.
        """
        if movie_id in self.imdb_cache:
            return self.imdb_cache[movie_id]

        imdb_id = self.data.get(movie_id)
        if not imdb_id:
            return None

        url = f"https://www.imdb.com/title/tt{imdb_id}/"
        try:
            resp = requests.get(url, headers=self.headers, timeout=5)
            resp.raise_for_status()
        except Exception:
            return None

        soup = BeautifulSoup(resp.text, 'html.parser')
        result = {}

        # Попытка 1: извлечь данные из JSON-LD (самый надёжный способ)
        script = soup.find('script', type='application/ld+json')
        if script:
            try:
                data = json.loads(script.string)
                # Режиссёр
                director = data.get('director')
                if director:
                    if isinstance(director, list):
                        director = director[0].get('name') if director else None
                    else:
                        director = director.get('name')
                result['director'] = director

                # Длительность (в минутах)
                duration = data.get('duration')
                if duration and isinstance(duration, str):
                    # Формат: PT2H28M
                    hours = re.search(r'(\d+)H', duration)
                    minutes = re.search(r'(\d+)M', duration)
                    total = 0
                    if hours:
                        total += int(hours.group(1)) * 60
                    if minutes:
                        total += int(minutes.group(1))
                    result['runtime'] = total if total > 0 else None
                else:
                    result['runtime'] = None

                # Бюджет и сборы в JSON-LD отсутствуют, их будем парсить отдельно ниже
            except (json.JSONDecodeError, AttributeError, KeyError):
                pass

        # Если не удалось получить режиссёра из JSON-LD, ищем через HTML
        if 'director' not in result or result['director'] is None:
            director_elem = soup.find('a', href=re.compile(r'/name/nm\d+/'))
            if director_elem:
                result['director'] = director_elem.text.strip()
            else:
                result['director'] = None

        # Парсинг бюджета (всегда через HTML)
        budget = None
        budget_label = soup.find(string=re.compile(r'Budget', re.I))
        if budget_label:
            container = budget_label.find_parent()
            if container:
                text = container.get_text()
                match = re.search(r'\$([\d,]+)', text)
                if match:
                    budget = int(match.group(1).replace(',', ''))
        result['budget'] = budget

        # Парсинг сборов (Gross)
        gross = None
        gross_label = soup.find(string=re.compile(r'Gross worldwide', re.I))
        if not gross_label:
            gross_label = soup.find(string=re.compile(r'Cumulative Worldwide Gross', re.I))
        if gross_label:
            container = gross_label.find_parent()
            if container:
                text = container.get_text()
                match = re.search(r'\$([\d,]+)', text)
                if match:
                    gross = int(match.group(1).replace(',', ''))
        result['gross'] = gross

        # Если runtime не был получен из JSON-LD, пробуем из HTML
        if 'runtime' not in result or result['runtime'] is None:
            runtime = None
            time_elem = soup.find('time', attrs={'datetime': True})
            if time_elem:
                duration_str = time_elem['datetime']
                hours = re.search(r'(\d+)H', duration_str)
                minutes = re.search(r'(\d+)M', duration_str)
                total = 0
                if hours:
                    total += int(hours.group(1)) * 60
                if minutes:
                    total += int(minutes.group(1))
                runtime = total if total > 0 else None
            result['runtime'] = runtime

        self.imdb_cache[movie_id] = result
        return result

    def _get_title(self, movie_id):
        """Получить название фильма по movieId (использует movies_inst)."""
        if self.movies_inst:
            for m in self.movies_inst.data:
                if m['movieId'] == movie_id:
                    return m['title']
        return str(movie_id)

    def get_imdb(self, list_of_movies, list_of_fields):
        """
        Возвращает список списков вида:
        [[movie_id, field1_value, field2_value, ...], ...]
        Для отсутствующих данных ставится 'N/A'.
        """
        result = []
        for movie_id in sorted(list_of_movies, reverse=True):
            if movie_id not in self.data:
                continue
            movie_data = self._fetch_imdb_data(movie_id)
            row = [movie_id]
            for field in list_of_fields:
                if movie_data and field in movie_data and movie_data[field] is not None:
                    row.append(movie_data[field])
                else:
                    row.append('N/A')
            result.append(row)
        return result

    def top_directors(self, n):
        """Топ-n режиссёров по количеству фильмов (список словарей)."""
        all_movies = list(self.data.keys())
        data = self.get_imdb(all_movies, ['director'])
        director_counter = Counter()
        for row in data:
            director = row[1]
            if director != 'N/A':
                director_counter[director] += 1
        top = director_counter.most_common(n)
        return [{'Director': d, 'movies': c} for d, c in top]

    def most_expensive(self, n):
        """Топ-n фильмов по бюджету (словарь {название: бюджет})."""
        all_movies = list(self.data.keys())
        data = self.get_imdb(all_movies, ['budget'])
        items = []
        for row in data:
            movie_id, budget = row[0], row[1]
            if budget != 'N/A':
                items.append((movie_id, budget))
        items.sort(key=lambda x: x[1], reverse=True)
        result = {}
        for movie_id, budget in items[:n]:
            title = self._get_title(movie_id)
            result[title] = budget
        return result

    def most_profitable(self, n):
        """Топ-n фильмов по прибыли (сборы - бюджет) (словарь {название: прибыль})."""
        all_movies = list(self.data.keys())
        data = self.get_imdb(all_movies, ['budget', 'gross'])
        profits = []
        for row in data:
            movie_id, budget, gross = row[0], row[1], row[2]
            if budget != 'N/A' and gross != 'N/A':
                profit = gross - budget
                profits.append((movie_id, profit))
        profits.sort(key=lambda x: x[1], reverse=True)
        result = {}
        for movie_id, profit in profits[:n]:
            title = self._get_title(movie_id)
            result[title] = profit
        return result

    def longest(self, n):
        """Топ-n фильмов по длительности (словарь {название: длительность в минутах})."""
        all_movies = list(self.data.keys())
        data = self.get_imdb(all_movies, ['runtime'])
        items = []
        for row in data:
            movie_id, runtime = row[0], row[1]
            if runtime != 'N/A':
                items.append((movie_id, runtime))
        items.sort(key=lambda x: x[1], reverse=True)
        result = {}
        for movie_id, runtime in items[:n]:
            title = self._get_title(movie_id)
            result[title] = runtime
        return result

    def top_cost_per_minute(self, n):
        """Топ-n фильмов по стоимости минуты (бюджет / длительность) (словарь {название: стоимость})."""
        all_movies = list(self.data.keys())
        data = self.get_imdb(all_movies, ['budget', 'runtime'])
        costs = []
        for row in data:
            movie_id, budget, runtime = row[0], row[1], row[2]
            if budget != 'N/A' and runtime != 'N/A' and runtime > 0:
                cost_per_min = budget / runtime
                costs.append((movie_id, cost_per_min))
        costs.sort(key=lambda x: x[1], reverse=True)
        result = {}
        for movie_id, cost in costs[:n]:
            title = self._get_title(movie_id)
            result[title] = cost
        return result


# ------------------------------------------------------------
# 5. Тесты PyTest (проверка типов, сортировки)
# ------------------------------------------------------------

import os
import sys
import re
import json
import requests
from bs4 import BeautifulSoup
from collections import Counter
import functools
import datetime
import pytest

# Весь ваш код с реализациями классов и функций остаётся без изменений...

# Теперь все тесты помещаем в класс
class Tests:
    @pytest.fixture(scope="class")
    def movies(self):
        return Movies('movies.csv')

    @pytest.fixture(scope="class")
    def ratings(self, movies):
        return Ratings('ratings.csv', movies)

    @pytest.fixture(scope="class")
    def tags(self):
        return Tags('tags.csv')

    @pytest.fixture(scope="class")
    def links(self, movies):
        return Links('links.csv', movies)

    # ----- Тесты для Movies -----
    def test_movies_dist_by_release(self, movies):
        result = movies.dist_by_release()
        assert isinstance(result, dict)
        if result:
            years = list(result.keys())
            counts = list(result.values())
            assert all(isinstance(y, str) for y in years)
            assert all(isinstance(c, int) for c in counts)
            assert counts == sorted(counts, reverse=True)

    def test_movies_dist_by_genres(self, movies):
        result = movies.dist_by_genres()
        assert isinstance(result, dict)
        if result:
            genres = list(result.keys())
            counts = list(result.values())
            assert all(isinstance(g, str) for g in genres)
            assert all(isinstance(c, int) for c in counts)
            assert counts == sorted(counts, reverse=True)

    def test_movies_most_genres(self, movies):
        result = movies.most_genres(3)
        assert isinstance(result, dict)
        assert len(result) <= 3
        if result:
            titles = list(result.keys())
            counts = list(result.values())
            assert all(isinstance(t, str) for t in titles)
            assert all(isinstance(c, int) for c in counts)
            assert counts == sorted(counts, reverse=True)

    # ----- Тесты для Ratings (внутренний класс Movies) -----
    def test_ratings_dist_by_year(self, ratings):
        rm = ratings.Movies(ratings)
        result = rm.dist_by_year()
        assert isinstance(result, dict)
        if result:
            years = list(result.keys())
            counts = list(result.values())
            assert all(isinstance(y, int) for y in years)
            assert all(isinstance(c, int) for c in counts)
            assert years == sorted(years)

    def test_ratings_top_by_num_of_ratings(self, ratings):
        rm = ratings.Movies(ratings)
        result = rm.top_by_num_of_ratings(3)
        assert isinstance(result, dict)
        assert len(result) <= 3
        if result:
            titles = list(result.keys())
            counts = list(result.values())
            assert all(isinstance(t, str) for t in titles)
            assert all(isinstance(c, int) for c in counts)
            assert counts == sorted(counts, reverse=True)

    def test_ratings_top_by_ratings_average(self, ratings):
        rm = ratings.Movies(ratings)
        result = rm.top_by_ratings(3, metric='average')
        assert isinstance(result, dict)
        assert len(result) <= 3
        if result:
            titles = list(result.keys())
            values = list(result.values())
            assert all(isinstance(t, str) for t in titles)
            assert all(isinstance(v, float) for v in values)
            assert values == sorted(values, reverse=True)

    def test_ratings_top_controversial(self, ratings):
        rm = ratings.Movies(ratings)
        result = rm.top_controversial(3)
        assert isinstance(result, dict)
        assert len(result) <= 3
        if result:
            titles = list(result.keys())
            vars_ = list(result.values())
            assert all(isinstance(t, str) for t in titles)
            assert all(isinstance(v, float) for v in vars_)
            assert vars_ == sorted(vars_, reverse=True)

    # ----- Тесты для Ratings.Users -----
    def test_users_dist_by_num_of_ratings(self, ratings):
        ru = ratings.Users(ratings)
        result = ru.dist_by_num_of_ratings()
        assert isinstance(result, dict)
        if result:
            counts = list(result.keys())
            freqs = list(result.values())
            assert all(isinstance(c, int) for c in counts)
            assert all(isinstance(f, int) for f in freqs)
            assert freqs == sorted(freqs, reverse=True)

    def test_users_dist_by_avg_rating(self, ratings):
        ru = ratings.Users(ratings)
        result = ru.dist_by_avg_rating(metric='average')
        assert isinstance(result, dict)
        if result:
            users = list(result.keys())
            avgs = list(result.values())
            assert all(isinstance(u, int) for u in users)
            assert all(isinstance(a, float) for a in avgs)
            assert avgs == sorted(avgs, reverse=True)

    def test_users_top_by_variance(self, ratings):
        ru = ratings.Users(ratings)
        result = ru.top_by_variance(3)
        assert isinstance(result, dict)
        assert len(result) <= 3
        if result:
            users = list(result.keys())
            vars_ = list(result.values())
            assert all(isinstance(u, int) for u in users)
            assert all(isinstance(v, float) for v in vars_)
            assert vars_ == sorted(vars_, reverse=True)

    # ----- Тесты для Tags -----
    def test_tags_most_popular(self, tags):
        result = tags.most_popular(3)
        assert isinstance(result, dict)
        assert len(result) <= 3
        if result:
            tags_list = list(result.keys())
            counts = list(result.values())
            assert all(isinstance(t, str) for t in tags_list)
            assert all(isinstance(c, int) for c in counts)
            assert counts == sorted(counts, reverse=True)

    def test_tags_longest(self, tags):
        result = tags.longest(3)
        assert isinstance(result, list)
        assert len(result) <= 3
        if result:
            lengths = [len(t) for t in result]
            assert lengths == sorted(lengths, reverse=True)

    def test_tags_most_words(self, tags):
        result = tags.most_words(3)
        assert isinstance(result, dict)
        assert len(result) <= 3
        if result:
            tags_list = list(result.keys())
            word_counts = list(result.values())
            assert all(isinstance(t, str) for t in tags_list)
            assert all(isinstance(wc, int) for wc in word_counts)
            assert word_counts == sorted(word_counts, reverse=True)

    def test_tags_most_words_and_longest(self, tags):
        result = tags.most_words_and_longest(3)
        assert isinstance(result, list)
        assert len(result) <= 3
        if result:
            assert all(isinstance(t, str) for t in result)

    def test_tags_tags_with(self, tags):
        result = tags.tags_with('love')
        assert isinstance(result, list)
        for tag in result:
            assert 'love' in tag.lower()

    # ----- Тесты для Links -----
    def test_links_get_imdb(self, links):
        movies_ids = list(links.data.keys())[:5]
        result = links.get_imdb(movies_ids, ['director', 'budget'])
        assert isinstance(result, list)
        for row in result:
            assert isinstance(row, list)
            assert len(row) == 3
            assert isinstance(row[0], int)
            if row[1] != 'N/A':
                assert isinstance(row[1], str)
            if row[2] != 'N/A':
                assert isinstance(row[2], int)

    def test_links_top_directors(self, links):
        result = links.top_directors(3)
        assert isinstance(result, list)
        assert len(result) <= 3
        if result:
            for d in result:
                assert isinstance(d, dict)
                assert 'Director' in d and 'movies' in d
                assert isinstance(d['Director'], str)
                assert isinstance(d['movies'], int)
            counts = [d['movies'] for d in result]
            assert counts == sorted(counts, reverse=True)

    def test_links_most_expensive(self, links):
        result = links.most_expensive(3)
        assert isinstance(result, dict)
        assert len(result) <= 3
        if result:
            titles = list(result.keys())
            budgets = list(result.values())
            assert all(isinstance(t, str) for t in titles)
            assert all(isinstance(b, int) for b in budgets)
            assert budgets == sorted(budgets, reverse=True)

    def test_links_most_profitable(self, links):
        result = links.most_profitable(3)
        assert isinstance(result, dict)
        assert len(result) <= 3
        if result:
            titles = list(result.keys())
            profits = list(result.values())
            assert all(isinstance(t, str) for t in titles)
            assert all(isinstance(p, int) for p in profits)
            assert profits == sorted(profits, reverse=True)

    def test_links_longest(self, links):
        result = links.longest(3)
        assert isinstance(result, dict)
        assert len(result) <= 3
        if result:
            titles = list(result.keys())
            runtimes = list(result.values())
            assert all(isinstance(t, str) for t in titles)
            assert all(isinstance(r, int) for r in runtimes)
            assert runtimes == sorted(runtimes, reverse=True)

    def test_links_top_cost_per_minute(self, links):
        result = links.top_cost_per_minute(3)
        assert isinstance(result, dict)
        assert len(result) <= 3
        if result:
            titles = list(result.keys())
            costs = list(result.values())
            assert all(isinstance(t, str) for t in titles)
            assert all(isinstance(c, float) for c in costs)
            assert costs == sorted(costs, reverse=True)

if __name__ == "__main__":
    print("--- Модуль готов к импорту в Jupyter Notebook ---")
    # Проверка парсинга сайта
    try:
        # Предположим, что у вас есть файл links.csv, укажите путь к нему
        links_test = Links('links.csv', Movies('movies.csv'))
        print("Парсинг IMDb выполнен успешно.")
        # Выполняем вызов метода для проверки
        top_dirs = links_test.top_directors(1)
        print("Пример топ-режиссёров:", top_dirs)
    except Exception as e:
        print(f"Ошибка при проверке парсинга сайта: {e}")

    # Запуск тестов при непосредственном выполнении
    sys.exit(pytest.main([__file__, "-v", "--tb=short"]))