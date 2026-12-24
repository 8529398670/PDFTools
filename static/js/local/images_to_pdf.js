// Images to PDF, in the browser: app/actions/images_to_pdf.py. The PDF is
// written here, byte by byte, one picture at a time, so only the picture in
// hand is ever in memory.
const LocalImages = {
  DEFAULTS: { page: "fit" , margin: 0 },
  LONG_SIDE: 792,
  PAGES: { a4: [ 595.276 , 841.89 ] , letter: [ 612 , 792 ] },
  MM: 72 / 25.4,
  PNG_SIGNATURE: [ 0x89 , 0x50 , 0x4e , 0x47 , 13 , 10 , 26 , 10 ],
  MAX_PIXELS: 200000000,
  ORIENTATIONS: { 1: "1 0 0 1 0 0" , 2: "-1 0 0 1 1 0" , 3: "-1 0 0 -1 1 1" , 4: "1 0 0 -1 0 1" ,
    5: "0 -1 -1 0 1 1" , 6: "0 -1 1 0 0 1" , 7: "0 1 1 0 0 0" , 8: "0 1 -1 0 1 0" },

  latin( bytes ) { return new TextDecoder( "latin1" ).decode( bytes ); },
  view( bytes ) { return new DataView( bytes.buffer , bytes.byteOffset , bytes.byteLength ); },

  async pipe( bytes , through ) {
    return new Uint8Array( await new Response( new Blob( [ bytes ] ).stream().pipeThrough( through ) ).arrayBuffer() );
  },

  exifOrientation( segment ) {
    if ( segment.length < 14 || this.latin( segment.subarray( 0 , 6 ) ) !== "Exif\0\0" ) return 1;
    const tiff = this.view( segment.subarray( 6 ) );
    const order = this.latin( segment.subarray( 6 , 8 ) );
    if ( order !== "II" && order !== "MM" ) return 1;
    const little = order === "II";
    try {
      const at = tiff.getUint32( 4 , little );
      const count = tiff.getUint16( at , little );
      for ( let index = 0 ; index < count ; index++ ) {
        const entry = at + 2 + index * 12;
        if ( tiff.getUint16( entry , little ) !== 0x0112 ) continue;
        const value = tiff.getUint16( entry + 8 , little );
        return this.ORIENTATIONS[ value ] ? value : 1;
      }
    } catch ( error ) { /* cut short */ }
    return 1;
  },

  jpeg( data ) {
    const view = this.view( data );
    let orientation = 1;
    let adobe = false;
    for ( let at = 2 ; at + 4 <= data.length ; ) {
      if ( data[ at ] !== 0xff ) break;
      const marker = data[ at + 1 ];
      if ( marker === 0xff ) { at += 1; continue; }
      if ( marker === 0x01 || ( marker >= 0xd0 && marker <= 0xd8 ) ) { at += 2; continue; }
      const length = view.getUint16( at + 2 );
      const segment = data.subarray( at + 4 , at + 2 + length );
      if ( marker === 0xe1 && orientation === 1 ) orientation = this.exifOrientation( segment );
      else if ( marker === 0xee && this.latin( segment.subarray( 0 , 5 ) ) === "Adobe" ) adobe = true;
      else if ( marker >= 0xc0 && marker <= 0xcf && ![ 0xc4 , 0xc8 , 0xcc ].includes( marker ) && segment.length >= 6 ) {
        const frame = this.view( segment );
        const [ bits , height , width , parts ] = [ frame.getUint8( 0 ) , frame.getUint16( 1 ) , frame.getUint16( 3 ) , frame.getUint8( 5 ) ];
        const space = { 1: "/DeviceGray" , 3: "/DeviceRGB" , 4: "/DeviceCMYK" }[ parts ];
        if ( bits !== 8 || !width || !height || !space ) break;
        return { width , height , data , orientation ,
          entries: "/ColorSpace " + space + " /BitsPerComponent 8 /Filter /DCTDecode" + ( parts === 4 && adobe ? " /Decode [ 1 0 1 0 1 0 1 0 ]" : "" ) };
      } else if ( marker === 0xda ) break;
      at += 2 + length;
    }
    throw new Error( "not_image" );
  },

  async png( data ) {
    const view = this.view( data );
    const chunks = { IDAT: [] };
    for ( let at = 8 ; at + 8 <= data.length ; ) {
      const length = view.getUint32( at );
      const name = this.latin( data.subarray( at + 4 , at + 8 ) );
      const body = data.subarray( at + 8 , at + 8 + length );
      if ( name === "IDAT" ) chunks.IDAT.push( body );
      else if ( name === "IEND" ) break;
      else chunks[ name ] = body;
      at += 12 + length;
    }
    if ( !chunks.IHDR || chunks.IHDR.length < 13 || !chunks.IDAT.length ) throw new Error( "not_image" );
    const head = this.view( chunks.IHDR );
    const [ width , height , bits , colour , interlaced ] = [ head.getUint32( 0 ) , head.getUint32( 4 ) , chunks.IHDR[ 8 ] , chunks.IHDR[ 9 ] , chunks.IHDR[ 12 ] ];
    if ( !width || !height || ![ 0 , 2 , 3 , 4 , 6 ].includes( colour ) ) throw new Error( "not_image" );
    const packed = new Uint8Array( chunks.IDAT.reduce( ( sum , part ) => sum + part.length , 0 ) );
    chunks.IDAT.reduce( ( at , part ) => { packed.set( part , at ); return at + part.length; } , 0 );
    if ( interlaced || ( chunks.tRNS && chunks.tRNS.length ) || colour === 4 || colour === 6 ) {
      return this.decoded( packed , { width , height , bits , colour , interlaced , table: chunks.PLTE , clear: chunks.tRNS } );
    }
    const parts = colour === 2 ? 3 : 1;
    let space = colour === 2 ? "/DeviceRGB" : "/DeviceGray";
    if ( colour === 3 ) {
      const table = chunks.PLTE || new Uint8Array( 0 );
      space = "[ /Indexed /DeviceRGB " + ( Math.floor( table.length / 3 ) - 1 ) + " <" + Array.from( table , ( byte ) => byte.toString( 16 ).padStart( 2 , "0" ) ).join( "" ) + "> ]";
    }
    return { width , height , data: packed , orientation: 1 ,
      entries: "/ColorSpace " + space + " /BitsPerComponent " + bits + " /Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors " + parts
        + " /BitsPerComponent " + bits + " /Columns " + width + " >>" };
  },

  // A transparent or interlaced PNG: its pixels as RGB, and what shows
  // through as a mask of its own.
  async decoded( packed , png ) {
    const { width , height , bits , colour } = png;
    if ( width * height > this.MAX_PIXELS ) throw new Error( "image_too_big" );
    let raw;
    try { raw = await this.pipe( packed , new DecompressionStream( "deflate" ) ); } catch ( error ) { throw new Error( "not_image" ); }
    const parts = { 0: 1 , 2: 3 , 3: 1 , 4: 2 , 6: 4 }[ colour ];
    const step = Math.max( 1 , parts * bits / 8 );
    const rgb = new Uint8Array( width * height * 3 );
    const alpha = new Uint8Array( width * height ).fill( 255 );
    const clear = png.clear && colour !== 3 ? Array.from( { length: png.clear.length >> 1 } , ( _ , i ) => png.clear[ i * 2 ] * 256 + png.clear[ i * 2 + 1 ] ) : null;
    const most = ( 1 << bits ) - 1;
    let at = 0;
    const passes = png.interlaced
      ? [ [ 0 , 0 , 8 , 8 ] , [ 4 , 0 , 8 , 8 ] , [ 0 , 4 , 4 , 8 ] , [ 2 , 0 , 4 , 4 ] , [ 0 , 2 , 2 , 4 ] , [ 1 , 0 , 2 , 2 ] , [ 0 , 1 , 1 , 2 ] ]
      : [ [ 0 , 0 , 1 , 1 ] ];
    for ( const [ x0 , y0 , dx , dy ] of passes ) {
      const across = Math.ceil( ( width - x0 ) / dx );
      if ( across <= 0 ) continue;
      const length = Math.ceil( across * parts * bits / 8 );
      let before = new Uint8Array( length );
      for ( let y = y0 ; y < height ; y += dy ) {
        if ( at + 1 + length > raw.length ) throw new Error( "not_image" );
        const filter = raw[ at ];
        const row = raw.subarray( at + 1 , at + 1 + length );
        at += 1 + length;
        for ( let i = 0 ; i < length ; i++ ) {
          const a = i >= step ? row[ i - step ] : 0;
          const b = before[ i ];
          const c = i >= step ? before[ i - step ] : 0;
          if ( filter === 1 ) row[ i ] += a;
          else if ( filter === 2 ) row[ i ] += b;
          else if ( filter === 3 ) row[ i ] += ( a + b ) >> 1;
          else if ( filter === 4 ) {
            const guess = a + b - c;
            const [ pa , pb , pc ] = [ Math.abs( guess - a ) , Math.abs( guess - b ) , Math.abs( guess - c ) ];
            row[ i ] += pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
          }
        }
        before = row;
        const sample = ( index ) => bits === 16 ? row[ index * 2 ] * 256 + row[ index * 2 + 1 ]
          : bits === 8 ? row[ index ] : ( row[ index * bits >> 3 ] >> ( 8 - bits - ( index * bits & 7 ) ) ) & most;
        const byte = ( value ) => bits === 16 ? value >> 8 : bits === 8 ? value : Math.floor( value * 255 / most );
        for ( let i = 0 , x = x0 ; x < width ; i++ , x += dx ) {
          const to = y * width + x;
          const first = sample( i * parts );
          if ( colour === 3 ) {
            const table = png.table || new Uint8Array( 0 );
            for ( let k = 0 ; k < 3 ; k++ ) rgb[ to * 3 + k ] = table[ first * 3 + k ] || 0;
            if ( png.clear && first < png.clear.length ) alpha[ to ] = png.clear[ first ];
          } else {
            const values = [ first ];
            for ( let k = 1 ; k < parts ; k++ ) values.push( sample( i * parts + k ) );
            const colours = colour === 0 || colour === 4 ? [ values[ 0 ] , values[ 0 ] , values[ 0 ] ] : values;
            for ( let k = 0 ; k < 3 ; k++ ) rgb[ to * 3 + k ] = byte( colours[ k ] );
            if ( colour === 4 || colour === 6 ) alpha[ to ] = byte( values[ parts - 1 ] );
            else if ( clear && values.every( ( value , k ) => value === clear[ k ] ) ) alpha[ to ] = 0;
          }
        }
      }
    }
    const deflate = () => new CompressionStream( "deflate" );
    return { width , height , orientation: 1 , data: await this.pipe( rgb , deflate() ),
      mask: alpha.some( ( value ) => value !== 255 ) ? await this.pipe( alpha , deflate() ) : null,
      entries: "/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode" };
  },

  async picture( data ) {
    if ( data[ 0 ] === 0xff && data[ 1 ] === 0xd8 ) return this.jpeg( data );
    if ( this.PNG_SIGNATURE.every( ( byte , at ) => data[ at ] === byte ) ) return this.png( data );
    throw new Error( "not_image" );
  },

  layout( options , width , height ) {
    const margin = options.margin * this.MM;
    if ( options.page === "fit" ) {
      const scale = this.LONG_SIDE / Math.max( width , height );
      return [ [ width * scale + 2 * margin , height * scale + 2 * margin ] , [ margin , margin , width * scale , height * scale ] ];
    }
    const [ short , tall ] = this.PAGES[ options.page ];
    const page = width > height ? [ tall , short ] : [ short , tall ];
    const room = [ page[ 0 ] - 2 * margin , page[ 1 ] - 2 * margin ];
    if ( room[ 0 ] < 9 || room[ 1 ] < 9 ) throw new Error( "margins_too_big" );
    const scale = Math.min( room[ 0 ] / width , room[ 1 ] / height );
    return [ page , [ ( page[ 0 ] - width * scale ) / 2 , ( page[ 1 ] - height * scale ) / 2 , width * scale , height * scale ] ];
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const FS = qpdf.module.FS;
    const target = work + "/images.pdf";
    await qpdf.prepare( target );
    const output = FS.open( target , "w" );
    const encoder = new TextEncoder();
    const places = [ 0 ];
    let at = 0;
    const write = ( piece ) => {
      const bytes = typeof piece === "string" ? encoder.encode( piece ) : piece;
      FS.write( output , bytes , 0 , bytes.length );
      at += bytes.length;
    };
    const object = ( number , head , data ) => {
      places[ number ] = at;
      write( number + " 0 obj\n" );
      if ( data === undefined ) write( head );
      else {
        write( "<< " + head + " /Length " + data.length + " >>\nstream\n" );
        write( data );
        write( "\nendstream" );
      }
      write( "\nendobj\n" );
    };
    // Objects 1 and 2 are the catalog and the page list, then four a page.
    const count = hooks.sources.length;
    try {
      write( "%PDF-1.5\n%" );
      write( Uint8Array.of( 0xe2 , 0xe3 , 0xcf , 0xd3 , 10 ) );
      object( 1 , "<< /Type /Catalog /Pages 2 0 R >>" );
      object( 2 , "<< /Type /Pages /Count " + count + " /Kids [ " + hooks.sources.map( ( _ , index ) => ( index * 4 + 3 ) + " 0 R" ).join( " " ) + " ] >>" );
      for ( let index = 0 ; index < count ; index++ ) {
        const picture = await this.picture( FS.readFile( hooks.sources[ index ].path ) );
        const { width , height , orientation } = picture;
        const [ size , place ] = this.layout( options , ...( orientation >= 5 ? [ height , width ] : [ width , height ] ) );
        const [ x , y , w , h ] = place.map( ( value ) => value.toFixed( 3 ) );
        const first = index * 4 + 3;
        object( first , "<< /Type /Page /Parent 2 0 R /MediaBox [ 0 0 " + size.map( ( value ) => Number( value.toFixed( 3 ) ) ).join( " " ) + " ] /Resources << /XObject << /Im0 "
          + ( first + 2 ) + " 0 R >> >> /Contents " + ( first + 1 ) + " 0 R >>" );
        object( first + 1 , "" , encoder.encode( "q " + w + " 0 0 " + h + " " + x + " " + y + " cm " + this.ORIENTATIONS[ orientation ] + " cm /Im0 Do Q" ) );
        const head = "/Type /XObject /Subtype /Image /Width " + width + " /Height " + height + " ";
        object( first + 2 , head + picture.entries + ( picture.mask ? " /SMask " + ( first + 3 ) + " 0 R" : "" ) , picture.data );
        if ( picture.mask ) object( first + 3 , head + "/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode" , picture.mask );
        else object( first + 3 , "null" );
        hooks.progress( ( index + 1 ) / count * 0.9 , hooks.sources[ index ].name );
      }
      const index = at;
      write( "xref\n0 " + places.length + "\n0000000000 65535 f \n" );
      write( places.slice( 1 ).map( ( place ) => String( place ).padStart( 10 , "0" ) + " 00000 n \n" ).join( "" ) );
      write( "trailer\n<< /Size " + places.length + " /Root 1 0 R >>\nstartxref\n" + index + "\n%%EOF\n" );
    } finally {
      FS.close( output );
    }
    const name = LocalPages.bare( sourceName ) + ( count === 1 ? "" : " - images" ) + ".pdf";
    await hooks.output( name , target , { pages: count , first_page: 1 , last_page: count , title: "" } );
    hooks.progress( 1 , name );
    return { pages: count };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalImages };
