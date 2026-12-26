// Every change on main is tested, built, and put live. Jenkins runs on the laptop, see jenkins/.
pipeline {
    agent any

    triggers { pollSCM('H/5 * * * *') } // looks for changes every 5 minutes

    parameters {
        string(name: 'VERSION', defaultValue: '', description: 'Leave empty to put the newest code live. To go back, give the version of an earlier run.')
    }

    options {
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '30'))
        timeout(time: 90, unit: 'MINUTES')
    }

    environment {
        IMAGE = 'ghcr.io/preshitajadhav292-glitch/cloud-cost-guard'
    }

    stages {
        stage('Version') {
            steps {
                script {
                    env.GOING_BACK = params.VERSION?.trim() ? 'yes' : 'no'
                    env.APP_VERSION = params.VERSION?.trim() ?: sh(script: 'git rev-parse --short=12 HEAD', returnStdout: true).trim()
                    if (!(env.APP_VERSION ==~ /[0-9a-f]{12}/)) {
                        error('A version has 12 characters, such as 59e4af7c0d12.')
                    }
                    currentBuild.displayName = "#${env.BUILD_NUMBER} ${env.APP_VERSION}"
                }
            }
        }

        stage('Test') {
            when { environment name: 'GOING_BACK', value: 'no' }
            steps { sh 'jenkins/test.sh' }
        }

        stage('Build and upload') {
            when { environment name: 'GOING_BACK', value: 'no' }
            environment { GITHUB_TOKEN = credentials('github-token') }
            steps {
                sh '''
                    docker build --platform linux/amd64 --provenance=false \
                        --build-arg APP_VERSION="$APP_VERSION" \
                        --label org.opencontainers.image.source=https://github.com/preshitajadhav292-glitch/cloud-cost-guard \
                        -t "$IMAGE:$APP_VERSION" -t "$IMAGE:latest" backend
                    echo "$GITHUB_TOKEN" | docker login ghcr.io -u preshitajadhav292-glitch --password-stdin
                    docker push "$IMAGE:$APP_VERSION"
                    docker push "$IMAGE:latest"
                '''
            }
            post { always { sh 'docker logout ghcr.io' } }
        }

        // Runs while the old version is still live, so a migration must never break the old code.
        stage('Update the database') {
            when {
                environment name: 'GOING_BACK', value: 'no'
                expression { env.DB_HOST ? true : false }
            }
            environment {
                DB_OWNER_PASSWORD = credentials('db-owner-password')
                DB_PASSWORD = credentials('db-password')
            }
            // The last three are settings of the app that this command does not use.
            steps {
                sh '''
                    docker run --rm -e DB_HOST -e DB_NAME -e DB_OWNER -e DB_OWNER_PASSWORD -e DB_USER -e DB_PASSWORD \
                        -e PGSSLMODE=verify-full -e PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt \
                        -e FRONTEND_ORIGIN=unused -e EMAIL_FROM=unused -e AWS_ISSUER=unused \
                        "$IMAGE:$APP_VERSION" alembic upgrade head
                '''
            }
        }

        stage('Put live') {
            when { expression { env.SERVER_URL ? true : false } }
            environment { RENDER_DEPLOY_HOOK = credentials('render-deploy-hook') }
            steps { sh 'jenkins/deploy.sh "$APP_VERSION"' }
        }
    }

    post {
        always { sh 'docker image rm "$IMAGE:$APP_VERSION" "$IMAGE:latest" || true' } // the laptop's disk is small
    }
}
