FROM node:20-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM eclipse-temurin:17-jdk-jammy AS runtime
ENV DEBIAN_FRONTEND=noninteractive
ENV ANDROID_SDK_ROOT=/opt/android
ENV APKTOOL_VERSION=3.0.3
ENV BUILD_TOOLS_VERSION=34.0.0
ENV CMDLINE_TOOLS_VERSION=11076708
ENV PATH="/opt/android/build-tools/34.0.0:/usr/local/bin:${PATH}"

RUN apt-get update && apt-get install -y --no-install-recommends \
      python3 python3-pip curl unzip ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL -o /usr/local/bin/apktool \
      https://raw.githubusercontent.com/iBotPeaches/Apktool/master/scripts/linux/apktool \
    && curl -fsSL -o /usr/local/bin/apktool.jar \
      https://github.com/iBotPeaches/Apktool/releases/download/v${APKTOOL_VERSION}/apktool_${APKTOOL_VERSION}.jar \
    && chmod +x /usr/local/bin/apktool /usr/local/bin/apktool.jar

RUN curl -fsSL -o /tmp/cmdline-tools.zip \
      https://dl.google.com/android/repository/commandlinetools-linux-${CMDLINE_TOOLS_VERSION}_latest.zip \
    && mkdir -p ${ANDROID_SDK_ROOT}/cmdline-tools \
    && unzip -q /tmp/cmdline-tools.zip -d ${ANDROID_SDK_ROOT}/cmdline-tools \
    && mv ${ANDROID_SDK_ROOT}/cmdline-tools/cmdline-tools ${ANDROID_SDK_ROOT}/cmdline-tools/latest \
    && yes | ${ANDROID_SDK_ROOT}/cmdline-tools/latest/bin/sdkmanager --sdk_root=${ANDROID_SDK_ROOT} \
         "build-tools;${BUILD_TOOLS_VERSION}" >/dev/null \
    && rm /tmp/cmdline-tools.zip

WORKDIR /app
COPY requirements.txt ./
RUN pip3 install --no-cache-dir --break-system-packages -r requirements.txt
COPY backend/ ./backend/
COPY --from=web /web/dist ./web/dist

ENV PORT=8080
EXPOSE 8080
CMD ["python3", "backend/server.py"]
