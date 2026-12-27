#!/usr/bin/env bash
# pom.xml 이 없는 저장소에서도 빌드와 테스트가 되도록 기본 Maven 부품을 tools/m2 에 수집. build-images.sh 가 Maven 컨테이너에서 실행 (인터넷 필요)
# 대상: teamcode/starter-pom.xml (JUnit 5), 같은 구성의 JUnit 4, 테스트 플러그인 버전을 생략한 두 경우
set -euo pipefail
pom=$1 out=$2 tmp=$(mktemp -d); mkdir -p "$out" "$tmp/src/main/java" "$tmp/src/test/java"; cd "$tmp"
echo 'class A { static int one() { return 1; } }' > src/main/java/A.java
five='import org.junit.jupiter.api.*; class ATest { @Test void one() { Assertions.assertEquals(1, A.one()); } }'
four='import org.junit.*; public class ATest { @Test public void one() { Assert.assertEquals(1, A.one()); } }'
junit4='s#<groupId>org.junit.jupiter</groupId><artifactId>junit-jupiter</artifactId><version>[^<]*#<groupId>junit</groupId><artifactId>junit</artifactId><version>4.13.2#'
grep -q 'org.junit.jupiter' "$pom"; grep -q 'maven-surefire-plugin' "$pom"
for v in "five:" "five:/maven-surefire-plugin/d" "four:$junit4" "four:$junit4;/maven-surefire-plugin/d"; do
  sed "${v#*:}" "$pom" > pom.xml; t=${v%%:*}; echo "${!t}" > src/test/java/ATest.java; rm -rf target
  mvn -q -B -ntp -Dmaven.repo.local="$out" test org.apache.maven.plugins:maven-dependency-plugin:3.11.0:build-classpath -Dmdep.outputFile=/tmp/cp
done
