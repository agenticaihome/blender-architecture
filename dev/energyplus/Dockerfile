# EnergyPlus (CPU only) + the CTE reference climates, for the optional e2e comparison of the
# monthly method with an hourly simulation: docker compose --profile energyplus run --rm energyplus
# Not part of the Celaut service.
FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl unzip \
        python3 python3-pytest libgomp1 libx11-6 && rm -rf /var/lib/apt/lists/*
ARG EPLUS=EnergyPlus-26.2.0-4bd7a1f26f-Linux-Ubuntu24.04-x86_64
ARG EPLUS_SHA256=b848da8236482a2171a67d7eab00c82162105b653ffab3ae3b6c2217c433a8a1
RUN curl -fsSL -o /tmp/eplus.tgz https://github.com/NREL/EnergyPlus/releases/download/v26.2.0/$EPLUS.tar.gz \
    && echo "$EPLUS_SHA256  /tmp/eplus.tgz" | sha256sum -c - \
    && mkdir -p /opt/energyplus && tar -xzf /tmp/eplus.tgz -C /opt/energyplus --strip-components=1 \
    && rm /tmp/eplus.tgz \
    && rm -rf /opt/energyplus/ExampleFiles /opt/energyplus/WeatherData /opt/energyplus/Documentation \
    && ln -s /opt/energyplus/energyplus /usr/local/bin/energyplus
# The CTE DB-HE reference climates (the official zip of codigotecnico.org).
ARG MET_SHA256=e62898df2d7ed4cd73ab1b8fe2df61719dab8322ea4e2df1d1f3812ccfad8a76
RUN curl -fsSL -A "Mozilla/5.0" -o /tmp/met.zip \
        https://www.codigotecnico.org/pdf/Documentos/HE/CTEdatosMET_20140418.zip \
    && echo "$MET_SHA256  /tmp/met.zip" | sha256sum -c - \
    && mkdir -p /opt/cte-climate && unzip -q /tmp/met.zip -d /opt/cte-climate && rm /tmp/met.zip
ENV CTE_CLIMATE_DIR=/opt/cte-climate
WORKDIR /src
CMD ["python3", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_energyplus.py"]
