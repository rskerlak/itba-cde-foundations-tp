# Ejercicio 1 – Dataset elegido: Yelp Open Dataset (Reputación digital & IoB)

**Fuente oficial:** https://www.yelp.com/dataset  

**Descripción breve:** Conjunto de datos público (uso académico/no comercial) con trazas reales de **reputación digital** y **comportamiento**: reseñas con estrellas, votos sociales (“useful”, “funny”, “cool”), check-ins (visitas), tips (consejos cortos), metadatos de usuarios y negocios (categorías, horarios, ubicación).  

**Formato:** 5 archivos **JSON** (uno por línea, “NDJSON”).  

**Motivo de elección:**  
- Representa **IoB** (Internet of Behaviors) y **reputación digital** de forma directa.  
- Volumen suficiente para practicar **modelado relacional** y **ETL** hacia PostgreSQL; ideal para los ejercicios 2–6 (Docker, DDL, carga con Python y reporting SQL).  
- Es estándar en portfolios de datos (analítica de reputación/engagement).

## Tablas y relaciones (borrador relacional)
- **business**(id, name, city, state, latitude, longitude, stars, review_count, is_open, …)  
- **business_category**(business_id, category) — 1:N desde business  
- **business_hours**(business_id, day_of_week, open_time, close_time) — normaliza horarios  
- **user**(id, name, yelping_since, review_count, fans, average_stars, useful, funny, cool, …)  
- **review**(id, user_id, business_id, stars, useful, funny, cool, date, text) — N:1 a user & business  
- **checkin**(business_id, checkin_ts)  
- **tip**(user_id, business_id, text, date, likes)

> Claves/índices (sugeridos para el futuro):  
> PK en ids; FKs `review.user_id -> user.id`, `review.business_id -> business.id`.  
> Índices: `review(business_id)`, `review(user_id)`, `review(date)`, `business(city,state)`, `checkin(business_id, checkin_ts)`.

## Preguntas de negocio (consultables con SQL)
1. **Calidad por categoría/ciudad:** Top 10 categorías con mayor `AVG(stars)` en una ciudad, filtrando negocios con ≥50 reviews.  
2. **Sesgo temporal:** Variación de `AVG(stars)` y proporción de reseñas 1★/5★ por **mes** y **ciudad**.  
3. **Engagement de usuarios:** Cohortes por `yelping_since` o `fans` con mayor cantidad de reseñas “useful/funny/cool” per cápita.  
4. **Estacionalidad de demanda:** Franjas horarias/días con más **check-ins** por categoría (p. ej., restaurantes vs. gimnasios).  
5. **Consistencia de calidad:** Negocios con `AVG(stars) ≥ 4.5` durante ≥12 meses consecutivos con ≥N reviews/mes.  
6. **Reputación vs afluencia:** Negocios con alta reputación pero baja densidad de check-ins (y viceversa) por barrio.

## Enlace y licencia
- Descarga/documentación: https://www.yelp.com/dataset  
- Licencia: uso académico/no comercial (ver términos en el sitio).
