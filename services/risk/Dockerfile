FROM maven:3.10.3-eclipse-temurin-25 AS build
WORKDIR /src
COPY pom.xml .
RUN mvn -q -B dependency:go-offline
COPY src ./src
RUN mvn -q -B package -DskipTests

FROM eclipse-temurin:25.0.5_8-jre
COPY --from=build /src/target/risk-0.1.0.jar /app/risk.jar
USER 1000
ENTRYPOINT ["java", "-jar", "/app/risk.jar"]
