// Blueprint web demo — all resources for a single-service Azure Container Apps deployment.
// Deployed at resource-group scope by main.bicep.
targetScope = 'resourceGroup'

@description('azd environment name — used to derive resource names.')
param environmentName string

@description('Azure region for all resources.')
param location string = resourceGroup().location

@description('Tags applied to every resource.')
param tags object = {}

@secure()
@description('Optional GitHub Models token. When empty, no secret/env var is created and the app uses the scripted interview.')
param githubToken string = ''

@description('Container image for the web service. azd overwrites this on `azd deploy`; the placeholder lets `azd provision` succeed before the image exists.')
param webImageName string = ''

@description('Azure OpenAI realtime endpoint for the voice interview (e.g. https://<res>.services.ai.azure.com). Empty disables voice — the UI falls back to text.')
param azureVoiceEndpoint string = ''

@description('Azure OpenAI realtime deployment name for voice. Empty disables voice.')
param azureVoiceDeployment string = ''

@description('Realtime output voice name (optional; the app defaults to "marin").')
param azureVoiceVoice string = ''

@secure()
@description('Azure OpenAI realtime API key for voice. Empty disables voice.')
param azureVoiceKey string = ''

// Voice turns on only when endpoint + deployment + key are all supplied — mirrors voice.available().
var voiceConfigured = !empty(azureVoiceEndpoint) && !empty(azureVoiceDeployment) && !empty(azureVoiceKey)

// Short, deterministic suffix for globally/locally unique names.
var resourceSuffix = take(uniqueString(subscription().id, environmentName, location), 6)
var placeholderImage = 'mcr.microsoft.com/azuredocs/containerapps-helloworld:latest'
var image = empty(webImageName) ? placeholderImage : webImageName

// The app listens on 8000 (see web/Dockerfile / gunicorn bind) — ingress target port MUST match.
var appPort = 8000

// Only wire the GitHub Models token when one is supplied — otherwise the demo runs secret-free.
// The ACR admin password is always stored as a secret so the app can pull the built image.
var secrets = concat(
  empty(githubToken) ? [] : [
    {
      name: 'github-token'
      value: githubToken
    }
  ],
  voiceConfigured ? [
    {
      name: 'azure-voice-key'
      value: azureVoiceKey
    }
  ] : [],
  [
    {
      name: 'acr-password'
      value: containerRegistry.listCredentials().passwords[0].value
    }
  ]
)
var baseEnv = [
  // Public-demo safety: the in-app deploy button only ever simulates.
  { name: 'BLUEPRINT_DEPLOY_DRYRUN', value: '1' }
  { name: 'PORT', value: string(appPort) }
]
var tokenEnv = empty(githubToken) ? [] : [
  { name: 'GITHUB_TOKEN', secretRef: 'github-token' }
]
// Voice env: endpoint/deployment/voice are plain; the key is referenced from the secret above.
var voicePlainEnv = voiceConfigured ? concat([
  { name: 'AZURE_VOICE_ENDPOINT', value: azureVoiceEndpoint }
  { name: 'AZURE_VOICE_DEPLOYMENT', value: azureVoiceDeployment }
], empty(azureVoiceVoice) ? [] : [
  { name: 'AZURE_VOICE_VOICE', value: azureVoiceVoice }
]) : []
var voiceKeyEnv = voiceConfigured ? [
  { name: 'AZURE_VOICE_KEY', secretRef: 'azure-voice-key' }
] : []
var containerEnv = concat(baseEnv, tokenEnv, voicePlainEnv, voiceKeyEnv)

// --- Observability ------------------------------------------------------------------------------
resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-${environmentName}-${resourceSuffix}'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

// --- Container Registry ------------------------------------------------------------------------
resource containerRegistry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: toLower(take('acr${replace(environmentName, '-', '')}${resourceSuffix}', 50))
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: {
    // Admin user enabled so the app pulls with registry username/password. This avoids an
    // AcrPull role assignment, which the deployer's Contributor-level access cannot create.
    adminUserEnabled: true
  }
}

// --- Container Apps environment -----------------------------------------------------------------
resource containerEnvResource 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-${environmentName}-${resourceSuffix}'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalytics.properties.customerId
        sharedKey: logAnalytics.listKeys().primarySharedKey
      }
    }
  }
}

// --- Web app ------------------------------------------------------------------------------------
resource web 'Microsoft.App/containerApps@2025-01-01' = {
  name: 'ca-web-${resourceSuffix}'
  location: location
  // azd matches this tag to the `web` service in azure.yaml to deploy the built image.
  tags: union(tags, { 'azd-service-name': 'web' })
  properties: {
    managedEnvironmentId: containerEnvResource.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: appPort
        transport: 'auto'
        allowInsecure: false
      }
      registries: [
        {
          server: containerRegistry.properties.loginServer
          username: containerRegistry.listCredentials().username
          passwordSecretRef: 'acr-password'
        }
      ]
      secrets: secrets
    }
    template: {
      containers: [
        {
          name: 'web'
          image: image
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: containerEnv
        }
      ]
      scale: {
        // In-memory sessions => never more than one replica. Scale to zero when idle.
        minReplicas: 0
        maxReplicas: 1
      }
    }
  }
}

output containerRegistryEndpoint string = containerRegistry.properties.loginServer
output webUrl string = 'https://${web.properties.configuration.ingress.fqdn}'
