# docker build -t bim2data .
# docker run --rm -v "$PWD:/data" bim2data convert /data/model.ifc
# DWG works when the image has LibreDWG's dwg2dxf (bim2data doctor says)
FROM python:3.12-slim
RUN apt-get update \
 && (apt-get install -y --no-install-recommends libredwg-tools \
     || echo "LibreDWG is not packaged for this base image; DWG input needs a converter") \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY bim2data ./bim2data
RUN pip install --no-cache-dir . pyyaml
WORKDIR /data
ENTRYPOINT ["bim2data"]
CMD ["--help"]
