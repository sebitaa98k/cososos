import secrets
from django.conf import settings
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from usuarios.models import CodigoRecuperacion, Usuario
from autenticacion.serializers import LoginSerializer, UsuarioResponseSerializer

class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        if serializer.is_valid():
            usuario = serializer.validated_data['user']
            token, _ = Token.objects.get_or_create(user=usuario)
            user_data = UsuarioResponseSerializer(usuario).data
            return Response({
                'message': 'Inicio de sesión exitoso.',
                'token': token.key,
                'usuario': user_data
            }, status=status.HTTP_200_OK)
        return Response({
            'message': 'Error en inicio de sesión.',
            'errors': serializer.errors
        }, status=status.HTTP_400_BAD_REQUEST)


class AdminLoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        if serializer.is_valid():
            usuario = serializer.validated_data['user']

            # RESTRICCIÓN EXCLUSIVA A ROLES ADMINISTRATIVOS
            if usuario.rol not in ['admin_plataforma', 'admin_colegio'] and not usuario.is_superuser and not usuario.is_staff:
                return Response({
                    'message': 'Acceso denegado. Este portal es exclusivo para usuarios administrativos.'
                }, status=status.HTTP_403_FORBIDDEN)

            # Para admin_colegio, verificar asignación a colegio
            if usuario.rol == 'admin_colegio' and not usuario.colegio_id:
                return Response({
                    'message': 'El usuario administrador no tiene un colegio asignado.'
                }, status=status.HTTP_403_FORBIDDEN)

            token, _ = Token.objects.get_or_create(user=usuario)
            user_data = UsuarioResponseSerializer(usuario).data
            return Response({
                'message': 'Inicio de sesión administrativo exitoso.',
                'token': token.key,
                'usuario': user_data
            }, status=status.HTTP_200_OK)

        return Response({
            'message': 'Credenciales incorrectas.',
            'errors': serializer.errors
        }, status=status.HTTP_400_BAD_REQUEST)

class SolicitarRecuperacionView(APIView):

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):

        email = request.data.get('email', '').strip().lower()

        if not email:
            return Response(
                {
                    'message': 'Ingresa tu correo electrónico.'
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        api_key = settings.RESEND_API_KEY

        if not api_key and not settings.DEBUG:
            return Response(
                {
                    'message':
                        'El servicio de correo no está configurado.'
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        try:
            usuario = Usuario.objects.get(
                email__iexact=email
            )

        except Usuario.DoesNotExist:

            # No revelamos si el correo existe o no.
            return Response({
                'message':
                    'Si el correo esta registrado, '
                    'recibiras un codigo de recuperacion.'
            })

        # Generar codigo de 6 digitos
        codigo = f'{secrets.randbelow(1000000):06d}'

        if api_key:
            import resend
            resend.api_key = api_key

            try:

                resend.Emails.send({
                    'from': 'onboarding@resend.dev',
                    'to': [usuario.email],
                    'subject':
                        'codigo para recuperar tu contraseña - Rutas Seguras',

                    'html': f'''
                        <div style="
                            font-family: Arial, sans-serif;
                            max-width: 600px;
                            margin: auto;
                            padding: 30px;
                        ">

                            <h1 style="color: #0f766e;">
                                Rutas Seguras
                            </h1>

                            <h2>
                                Recuperar contraseña
                            </h2>

                            <p>
                                Hola {usuario.first_name or ''},
                            </p>

                            <p>
                                Recibimos una solicitud para
                                recuperar tu contraseña.
                            </p>

                            <p>
                                Tu codigo de recuperacion es:
                            </p>

                            <div style="
                                font-size: 32px;
                                font-weight: bold;
                                letter-spacing: 8px;
                                color: #173330;
                                padding: 20px;
                                text-align: center;
                                background: #e8f5f3;
                                border-radius: 12px;
                            ">
                                {codigo}
                            </div>

                            <p>
                                Este codigo es valido durante
                                <strong>10 minutos</strong>.
                            </p>

                            <p>
                                Si tu no solicitaste este cambio,
                                puedes ignorar este correo.
                            </p>

                            <p>
                                Tu ruta escolar, más segura. 🚌
                            </p>

                        </div>
                    '''
                })

            except Exception as error:

                print(
                    'Error enviando correo de recuperacion:',
                    error
                )

                return Response(
                    {
                        'message':
                            'No se pudo enviar el correo de recuperacion.'
                    },
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
        else:
            print(f'[MODO DEV] codigo de recuperacion para {usuario.email}: {codigo}')

        # Solo se invalida el codigo anterior cuando el correo se envia
        CodigoRecuperacion.objects.filter(
            usuario=usuario,
            usado=False
        ).update(usado=True)

        CodigoRecuperacion.objects.create(
            usuario=usuario,
            codigo=codigo
        )

        return Response({
            'message':
                'Si el correo esta registrado, '
                'recibira un codigo de recuperacion.'
        })


class ConfirmarRecuperacionView(APIView):

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):

        email = request.data.get(
            'email', ''
        ).strip().lower()

        codigo = request.data.get(
            'codigo', ''
        ).strip()

        nueva_password = request.data.get(
            'nueva_password', ''
        )

        if not email or not codigo or not nueva_password:

            return Response(
                {
                    'message':
                        'Correo, codigo y nueva contraseña '
                        'son obligatorios.'
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if len(codigo) != 6 or not codigo.isdigit():

            return Response(
                {
                    'message':
                        'El codigo debe tener 6 digitos.'
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if len(nueva_password) < 8:

            return Response(
                {
                    'message':
                        'La contraseña debe tener al menos '
                        '8 caracteres.'
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        try:

            usuario = Usuario.objects.get(
                email__iexact=email
            )

        except Usuario.DoesNotExist:

            return Response(
                {
                    'message':
                        'Codigo de recuperacion es invalido.'
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        recuperacion = CodigoRecuperacion.objects.filter(
            usuario=usuario,
            codigo=codigo,
            usado=False
        ).order_by('-creado_en').first()

        if not recuperacion:

            return Response(
                {
                    'message':
                        'El codigo de recuperacion es incorrecto.'
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if not recuperacion.esta_vigente():

            return Response(
                {
                    'message':
                        'El codigo de recuperacion ha expirado.'
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # Cambiar contraseña usando el sistema de hash de Django
        usuario.set_password(nueva_password)
        usuario.debe_cambiar_password = False
        usuario.save()

        # Marcar codigo como utilizado
        recuperacion.usado = True
        recuperacion.save(
            update_fields=['usado']
        )

        # Invalidar cualquier otro codigo pendiente
        CodigoRecuperacion.objects.filter(
            usuario=usuario,
            usado=False
        ).update(usado=True)

        return Response({
            'message':
                'Contraseña actualizada correctamente.'
        })


class CambiarPasswordView(APIView):
    """Cambio de contraseña propio, para cualquier rol."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from usuarios.password_inicial import LARGO_MINIMO_NUEVA

        usuario = request.user
        actual = request.data.get('password_actual', '')
        nueva = request.data.get('nueva_password', '')

        if not actual or not nueva:
            return Response(
                {'message': 'Debes ingresar tu contraseña actual y la nueva.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not usuario.check_password(actual):
            return Response(
                {'message': 'La contraseña actual es incorrecta.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if nueva == actual:
            return Response(
                {'message': 'La nueva contraseña debe ser distinta a la actual.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(nueva) < LARGO_MINIMO_NUEVA:
            return Response(
                {'message': f'La nueva contraseña debe tener al menos {LARGO_MINIMO_NUEVA} caracteres.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        usuario.set_password(nueva)
        usuario.debe_cambiar_password = False
        usuario.save(update_fields=['password', 'debe_cambiar_password'])
        return Response({
            'message': 'Contraseña actualizada exitosamente.',
            'usuario': UsuarioResponseSerializer(usuario).data,
        })
